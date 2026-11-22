from django.db import transaction
from django.db.models import Sum, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import exceptions

from billing.models import Bill, BillItem, CreditNote, CreditNoteItem, DeviceSequenceTracker, PaymentMode, BillStatus, RefundMode
from inventory.models import Item, ItemVariant, StockMovementReason
from inventory.services import StockService
from ledgers.models import Customer, CustomerLedgerEntry, CustomerEntryType, PaymentMode as LedgerPaymentMode
from audit.models import AuditLogEntry, AuditAction

class BillingService:
    @staticmethod
    def get_next_bill_number(shop, device_id='COUNTER1'):
        with transaction.atomic():
            tracker, _ = DeviceSequenceTracker.objects.select_for_update().get_or_create(
                shop=shop,
                device_id=device_id,
                defaults={'last_sequence': 0}
            )
            tracker.last_sequence += 1
            tracker.save()
            bill_number = f"{shop.prefix}-{device_id}-{tracker.last_sequence:06d}"
            return bill_number, tracker.last_sequence

    @staticmethod
    @transaction.atomic
    def create_bill_atomic(shop, user, validated_data):
        device_id = validated_data.get('device_id', 'COUNTER1')
        bill_number = validated_data.get('bill_number')
        local_sequence = validated_data.get('local_sequence')

        # Idempotency check: if bill_number provided and already exists for this shop, return it
        if bill_number:
            existing = Bill.objects.filter(shop=shop, bill_number=bill_number).first()
            if existing:
                return existing, False  # (bill, created=False)

        # Generate sequence if not provided
        if not bill_number or not local_sequence:
            generated_number, seq = BillingService.get_next_bill_number(shop, device_id)
            if not bill_number:
                bill_number = generated_number
            if not local_sequence:
                local_sequence = seq

        items_input = validated_data['items']
        item_ids = [item_data['item_id'] for item_data in items_input]

        # Double-sale prevention: row-level lock on items
        locked_items = {
            str(item.id): item
            for item in Item.objects.select_for_update().filter(id__in=item_ids, shop=shop)
        }

        # Calculate totals
        total_amount_paise = 0
        bill_items_to_create = []

        for item_data in items_input:
            item_id = str(item_data['item_id'])
            if item_id not in locked_items:
                raise exceptions.ValidationError(f"Item {item_id} not found in this shop.")

            item = locked_items[item_id]
            variant_id = item_data.get('variant_id')
            variant = None
            if variant_id:
                variant = get_object_or_404(ItemVariant, id=variant_id, item=item)
                unit_price = variant.effective_selling_price_paise
                item_name = f"{item.name} - {variant.name}"
            else:
                unit_price = item_data.get('unit_price_paise') or item.selling_price_paise
                item_name = item.name

            quantity = item_data['quantity']
            line_gross = unit_price * quantity
            line_disc_paise = item_data.get('discount_paise', 0)
            line_disc_pct = item_data.get('discount_percent', 0.0)
            line_disc_reason = item_data.get('discount_reason', '')

            if line_disc_pct and not line_disc_paise:
                line_disc_paise = int((line_gross * float(line_disc_pct)) / 100)

            subtotal = max(0, line_gross - line_disc_paise)
            total_amount_paise += subtotal

            bill_items_to_create.append({
                'item': item,
                'variant': variant,
                'item_name': item_name,
                'quantity': quantity,
                'unit_price_paise': unit_price,
                'discount_paise': line_disc_paise,
                'discount_percent': line_disc_pct,
                'discount_reason': line_disc_reason,
                'subtotal_paise': subtotal
            })

        discount_paise = validated_data.get('discount_paise', 0)
        tax_paise = validated_data.get('tax_paise', 0)
        final_amount_paise = max(0, total_amount_paise - discount_paise + tax_paise)

        payment_mode = validated_data['payment_mode']
        cash_amount = validated_data.get('cash_amount_paise', 0)
        upi_amount = validated_data.get('upi_amount_paise', 0)
        udhaar_amount = validated_data.get('udhaar_amount_paise', 0)

        if payment_mode == PaymentMode.CASH:
            cash_amount = final_amount_paise
            upi_amount = 0
            udhaar_amount = 0
        elif payment_mode == PaymentMode.UPI:
            upi_amount = final_amount_paise
            cash_amount = 0
            udhaar_amount = 0
        elif payment_mode == PaymentMode.UDHAAR:
            udhaar_amount = final_amount_paise
            cash_amount = 0
            upi_amount = 0
        elif payment_mode == PaymentMode.SPLIT:
            split_total = cash_amount + upi_amount + udhaar_amount
            if split_total != final_amount_paise:
                raise exceptions.ValidationError(
                    f"Split payments sum (₹{split_total/100:.2f}) does not match final bill amount (₹{final_amount_paise/100:.2f})."
                )

        customer = None
        customer_id = validated_data.get('customer_id')
        if customer_id:
            customer = get_object_or_404(Customer, id=customer_id, shop=shop)

        # Create Bill record
        bill = Bill.objects.create(
            shop=shop,
            bill_number=bill_number,
            device_id=device_id,
            local_sequence=local_sequence,
            customer=customer,
            total_amount_paise=total_amount_paise,
            discount_paise=discount_paise,
            tax_paise=tax_paise,
            final_amount_paise=final_amount_paise,
            payment_mode=payment_mode,
            cash_amount_paise=cash_amount,
            upi_amount_paise=upi_amount,
            udhaar_amount_paise=udhaar_amount,
            status=BillStatus.COMPLETED,
            notes=validated_data.get('notes', ''),
            created_by=user
        )

        # Create BillItems and Decrement Stock atomically
        total_line_discounts = 0
        for line in bill_items_to_create:
            BillItem.objects.create(
                bill=bill,
                item=line['item'],
                variant=line['variant'],
                item_name=line['item_name'],
                quantity=line['quantity'],
                unit_price_paise=line['unit_price_paise'],
                discount_paise=line['discount_paise'],
                discount_percent=line['discount_percent'],
                discount_reason=line['discount_reason'],
                subtotal_paise=line['subtotal_paise']
            )
            total_line_discounts += line['discount_paise']

            # Auto-decrement stock via immutable ledger
            StockService.record_movement(
                shop=shop,
                item=line['item'],
                variant=line['variant'],
                delta=-line['quantity'],
                reason=StockMovementReason.SALE,
                reference_id=bill.bill_number,
                notes=f"Sold on Bill {bill.bill_number}",
                user=user
            )

        # If Udhaar is part of the bill, record in Customer ledger
        if udhaar_amount > 0 and customer:
            CustomerLedgerEntry.objects.create(
                shop=shop,
                customer=customer,
                entry_type=CustomerEntryType.CREDIT_GIVEN,
                amount_paise=udhaar_amount,
                notes=f"Bill {bill.bill_number} (Udhaar)",
                reference_id=bill.bill_number,
                created_by=user
            )

        # Audit discount if line or bill discount was applied
        total_discount_given = total_line_discounts + discount_paise
        if total_discount_given > 0:
            AuditLogEntry.objects.create(
                shop=shop,
                user=user,
                model_name='Bill',
                record_id=str(bill.id),
                action=AuditAction.DISCOUNT_APPLIED,
                old_values={'discount_paise': 0},
                new_values={
                    'total_discount_paise': total_discount_given,
                    'line_discounts_paise': total_line_discounts,
                    'bill_discount_paise': discount_paise,
                    'bill_number': bill.bill_number
                },
                notes=f"Discount of ₹{total_discount_given/100:.2f} applied on Bill {bill.bill_number}"
            )

        return bill, True

    @staticmethod
    @transaction.atomic
    def cancel_bill_atomic(shop, bill_id, user, owner_pin, reason):
        bill = get_object_or_404(Bill.objects.select_for_update(), id=bill_id, shop=shop)

        if bill.status == BillStatus.CANCELLED:
            raise exceptions.ValidationError("This bill has already been cancelled.")

        if bill.created_at.date() != timezone.now().date():
            raise exceptions.ValidationError("Bills can only be cancelled on the same calendar day.")

        expected_pin = shop.owner_pin or '1234'
        if not owner_pin or str(owner_pin).strip() != str(expected_pin).strip():
            raise exceptions.PermissionDenied("Invalid owner PIN.")

        if not reason or not reason.strip():
            raise exceptions.ValidationError("A cancellation reason is required.")

        # Update bill status
        bill.status = BillStatus.CANCELLED
        bill.cancelled_at = timezone.now()
        bill.cancelled_by = user
        bill.cancellation_reason = reason.strip()
        bill.save(update_fields=['status', 'cancelled_at', 'cancelled_by', 'cancellation_reason', 'updated_at'])

        # Restore stock for each item in bill
        for b_item in bill.items.all():
            StockService.record_movement(
                shop=shop,
                item=b_item.item,
                variant=b_item.variant,
                delta=b_item.quantity,
                reason=StockMovementReason.RETURN,
                reference_id=bill.bill_number,
                notes=f"Restored from cancelled bill {bill.bill_number}: {reason.strip()}",
                user=user
            )

        # Reverse udhaar if applicable
        if bill.udhaar_amount_paise > 0 and bill.customer:
            CustomerLedgerEntry.objects.create(
                shop=shop,
                customer=bill.customer,
                entry_type=CustomerEntryType.PAYMENT_RECEIVED,
                amount_paise=bill.udhaar_amount_paise,
                notes=f"Cancellation reversal for bill {bill.bill_number}",
                reference_id=f"REV-{bill.bill_number}",
                created_by=user
            )

        # Audit log
        AuditLogEntry.objects.create(
            shop=shop,
            user=user,
            model_name='Bill',
            record_id=str(bill.id),
            action=AuditAction.BILL_CANCELLED,
            old_values={'status': BillStatus.COMPLETED, 'final_amount_paise': bill.final_amount_paise},
            new_values={'status': BillStatus.CANCELLED, 'reason': reason.strip()},
            notes=f"Cancelled bill {bill.bill_number}: {reason.strip()}"
        )

        return bill


class CreditNoteService:
    @staticmethod
    def get_next_credit_note_number(shop):
        count = CreditNote.objects.filter(shop=shop).count()
        return f"{shop.prefix}-CN-{count + 1:06d}"

    @staticmethod
    @transaction.atomic
    def create_credit_note(shop, original_bill_id, items_data, refund_mode, reason, user):
        bill = get_object_or_404(Bill.objects.select_for_update(), id=original_bill_id, shop=shop)
        if bill.status != BillStatus.COMPLETED:
            raise exceptions.ValidationError("Returns can only be made against completed bills.")

        original_items = {str(bi.id): bi for bi in bill.items.all()}
        total_paise = 0
        items_to_create = []
        for entry in items_data:
            bill_item_id = str(entry['bill_item_id'])
            qty = entry['quantity']
            if bill_item_id not in original_items:
                raise exceptions.ValidationError(f"BillItem {bill_item_id} does not belong to this bill.")
            bi = original_items[bill_item_id]
            if qty > bi.quantity:
                raise exceptions.ValidationError(f"Return qty {qty} exceeds original qty {bi.quantity} for {bi.item_name}.")
            subtotal = bi.unit_price_paise * qty
            total_paise += subtotal
            items_to_create.append({'bi': bi, 'qty': qty, 'subtotal': subtotal})

        cn_number = CreditNoteService.get_next_credit_note_number(shop)
        cn = CreditNote.objects.create(
            shop=shop,
            credit_note_number=cn_number,
            original_bill=bill,
            customer=bill.customer,
            refund_mode=refund_mode,
            total_amount_paise=total_paise,
            reason=reason or '',
            created_by=user
        )

        for entry in items_to_create:
            bi = entry['bi']
            CreditNoteItem.objects.create(
                credit_note=cn, bill_item=bi, item=bi.item, variant=bi.variant,
                item_name=bi.item_name, quantity=entry['qty'],
                unit_price_paise=bi.unit_price_paise, subtotal_paise=entry['subtotal']
            )
            StockService.record_movement(
                shop=shop, item=bi.item, variant=bi.variant, delta=entry['qty'],
                reason=StockMovementReason.RETURN, reference_id=cn_number,
                notes=f"Return via {cn_number}", user=user
            )

        if refund_mode == RefundMode.CUSTOMER_CREDIT and bill.customer:
            CustomerLedgerEntry.objects.create(
                shop=shop, customer=bill.customer,
                entry_type=CustomerEntryType.CREDIT_NOTE, amount_paise=total_paise,
                notes=f"Credit note {cn_number} for bill {bill.bill_number}",
                reference_id=cn_number, created_by=user
            )

        AuditLogEntry.objects.create(
            shop=shop, user=user, model_name='CreditNote', record_id=str(cn.id),
            action=AuditAction.CREDIT_NOTE_ISSUED,
            new_values={'credit_note_number': cn_number, 'total_paise': total_paise, 'refund_mode': refund_mode},
            notes=f"Credit note {cn_number} issued for bill {bill.bill_number}"
        )
        return cn

