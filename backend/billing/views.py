import urllib.parse
from django.shortcuts import get_object_or_404
from django.db.models import Sum, Q
from rest_framework import viewsets, status, permissions, exceptions
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action

from shops.models import Shop, ShopMember, Role
from billing.models import Bill, HeldBill, CreditNote, PaymentMode
from billing.serializers import (
    BillSerializer, CreateBillInputSerializer, CancelBillInputSerializer,
    HeldBillSerializer, CreateHeldBillInputSerializer,
    CreditNoteSerializer, CreateCreditNoteInputSerializer
)
from billing.services import BillingService, CreditNoteService
from ledgers.models import Customer, CustomerLedgerEntry, CustomerEntryType
from audit.models import AuditLogEntry, AuditAction
from common.phone import build_wa_me_url

class ShopContextMixin:
    def get_shop(self):
        shop_id = self.request.query_params.get('shop_id') or self.request.data.get('shop')
        if not shop_id and hasattr(self, 'kwargs') and 'shop_id' in self.kwargs:
            shop_id = self.kwargs['shop_id']
        if not shop_id:
            member = ShopMember.objects.filter(user=self.request.user).first()
            if member:
                return member.shop
            return Shop.objects.filter(owner=self.request.user).first()
        return get_object_or_404(Shop, id=shop_id)


class BillViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = BillSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return Bill.objects.none()
        qs = Bill.objects.filter(shop=shop)

        payment_mode = self.request.query_params.get('payment_mode')
        if payment_mode:
            qs = qs.filter(payment_mode=payment_mode)

        customer_id = self.request.query_params.get('customer')
        if customer_id:
            qs = qs.filter(customer_id=customer_id)

        return qs

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = CreateBillInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # POS-02: Check cashier discount limit against shop configuration
        member = ShopMember.objects.filter(shop=shop, user=request.user).first()
        is_cashier = (shop.owner != request.user) and (member is not None and member.role == Role.CASHIER)
        if is_cashier:
            max_pct = shop.max_cashier_discount_percent
            max_paise = shop.max_cashier_discount_paise
            exceeded = False

            # Check per-line item discounts
            for item_data in serializer.validated_data.get('items', []):
                pct = item_data.get('discount_percent', 0.0)
                paise = item_data.get('discount_paise', 0)
                if pct and pct > max_pct:
                    exceeded = True
                    break
                if paise and paise > max_paise:
                    exceeded = True
                    break

            # Check bill-level flat discount
            if serializer.validated_data.get('discount_paise', 0) > max_paise:
                exceeded = True

            if exceeded:
                pin_provided = serializer.validated_data.get('owner_pin') or request.data.get('owner_pin')
                expected_pin = shop.owner_pin or '1234'
                if not pin_provided or str(pin_provided).strip() != str(expected_pin).strip():
                    raise exceptions.PermissionDenied(
                        f"Discount exceeds cashier maximum limit ({max_pct}% or ₹{max_paise/100:.2f}). Owner PIN required."
                    )

        # UDHR-01: Check customer udhaar credit limit
        udhaar_paise = serializer.validated_data.get('udhaar_amount_paise', 0)
        customer_id = serializer.validated_data.get('customer_id')
        if udhaar_paise > 0 and customer_id:
            customer = Customer.objects.filter(id=customer_id, shop=shop).first()
            if customer and customer.credit_limit_paise > 0:
                current_balance = (
                    (CustomerLedgerEntry.objects.filter(customer=customer, entry_type=CustomerEntryType.CREDIT_GIVEN)
                     .aggregate(total=Sum('amount_paise'))['total'] or 0) -
                    (CustomerLedgerEntry.objects.filter(customer=customer, entry_type__in=[CustomerEntryType.PAYMENT_RECEIVED, CustomerEntryType.CREDIT_NOTE])
                     .aggregate(total=Sum('amount_paise'))['total'] or 0)
                )
                if current_balance + udhaar_paise > customer.credit_limit_paise:
                    pin_provided = serializer.validated_data.get('owner_pin') or request.data.get('owner_pin')
                    expected_pin = shop.owner_pin or '1234'
                    if not pin_provided or str(pin_provided).strip() != str(expected_pin).strip():
                        raise exceptions.PermissionDenied(
                            f"Customer credit limit of ₹{customer.credit_limit_paise/100:.2f} exceeded "
                            f"(Current: ₹{current_balance/100:.2f}). Owner PIN override required."
                        )
                    AuditLogEntry.objects.create(
                        shop=shop, user=request.user, model_name='Customer',
                        record_id=str(customer.id), action=AuditAction.UDHAAR_LIMIT_OVERRIDDEN,
                        new_values={'credit_limit_paise': customer.credit_limit_paise, 'udhaar_paise': udhaar_paise, 'current_balance': current_balance},
                        notes=f"Owner overrode credit limit for {customer.name}"
                    )

        bill, created = BillingService.create_bill_atomic(
            shop=shop,
            user=request.user,
            validated_data=serializer.validated_data
        )

        resp_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(BillSerializer(bill, context={'request': request}).data, status=resp_status)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel(self, request, pk=None):
        shop = self.get_shop()
        bill = self.get_object()
        serializer = CancelBillInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        cancelled_bill = BillingService.cancel_bill_atomic(
            shop=shop,
            bill_id=bill.id,
            user=request.user,
            owner_pin=serializer.validated_data['owner_pin'],
            reason=serializer.validated_data['reason']
        )
        return Response(BillSerializer(cancelled_bill, context={'request': request}).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='reprint')
    def reprint(self, request, pk=None):
        shop = self.get_shop()
        bill = self.get_object()
        bill.reprint_count += 1
        bill.save(update_fields=['reprint_count', 'updated_at'])

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='Bill',
            record_id=str(bill.id),
            action=AuditAction.BILL_REPRINTED,
            notes=f"Reprinted bill {bill.bill_number} (Reprint #{bill.reprint_count})"
        )
        return Response(BillSerializer(bill, context={'request': request}).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='resend-whatsapp')
    def resend_whatsapp(self, request, pk=None):
        shop = self.get_shop()
        bill = self.get_object()
        bill.resend_count += 1
        bill.save(update_fields=['resend_count', 'updated_at'])

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='Bill',
            record_id=str(bill.id),
            action=AuditAction.BILL_RESENT,
            notes=f"Resent WhatsApp for bill {bill.bill_number} (Resend #{bill.resend_count})"
        )

        phone = ""
        if bill.customer and bill.customer.phone:
            phone = bill.customer.phone

        lines = [f"{item.item_name} x {item.quantity} = Rs {item.subtotal_paise/100:.2f}" for item in bill.items.all()]
        items_text = "\n".join(lines)
        amount_rs = f"{bill.final_amount_paise / 100:.2f}"
        msg = (
            f"*{bill.shop.name}*\n"
            f"Bill No: {bill.bill_number}\n"
            f"------------------\n"
            f"{items_text}\n"
            f"------------------\n"
            f"Total: Rs {amount_rs}\n"
            f"Mode: {bill.payment_mode}\n"
            f"Dhanyawad! Phir aaiye!"
        )
        wa_url = build_wa_me_url(phone, msg) if phone else f"https://wa.me/?text={urllib.parse.quote(msg)}"

        return Response({
            'bill_number': bill.bill_number,
            'phone': phone,
            'resend_count': bill.resend_count,
            'message': msg,
            'whatsapp_url': wa_url
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='whatsapp-link')
    def whatsapp_link(self, request, pk=None):
        bill = self.get_object()
        phone = ""
        if bill.customer and bill.customer.phone:
            phone = bill.customer.phone.strip().replace('+', '').replace('-', '')
            if len(phone) == 10:
                phone = f"91{phone}"

        lines = [f"{item.item_name} x {item.quantity} = Rs {item.subtotal_paise/100:.2f}" for item in bill.items.all()]
        items_text = "\n".join(lines)
        amount_rs = f"{bill.final_amount_paise / 100:.2f}"

        msg = (
            f"*{bill.shop.name}*\n"
            f"Bill No: {bill.bill_number}\n"
            f"------------------\n"
            f"{items_text}\n"
            f"------------------\n"
            f"Total: Rs {amount_rs}\n"
            f"Mode: {bill.payment_mode}\n"
            f"Dhanyawad! Phir aaiye!"
        )
        encoded_msg = urllib.parse.quote(msg)
        wa_url = f"https://wa.me/{phone}?text={encoded_msg}" if phone else f"https://wa.me/?text={encoded_msg}"

        return Response({
            'bill_number': bill.bill_number,
            'phone': phone,
            'message': msg,
            'whatsapp_url': wa_url
        })


class NextBillSequenceView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        device_id = request.query_params.get('device_id', 'COUNTER1')
        bill_number, seq = BillingService.get_next_bill_number(shop, device_id)
        return Response({
            'bill_number': bill_number,
            'device_id': device_id,
            'sequence': seq
        })


class HeldBillViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = HeldBillSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return HeldBill.objects.none()
        return HeldBill.objects.filter(shop=shop)

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = CreateHeldBillInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        customer = None
        if data.get('customer_id'):
            customer = Customer.objects.filter(id=data['customer_id'], shop=shop).first()

        held_bill = HeldBill.objects.create(
            shop=shop,
            device_id=data.get('device_id', 'COUNTER1'),
            label=data['label'],
            customer=customer,
            cart_data=data['cart_data'],
            notes=data.get('notes', ''),
            created_by=request.user
        )

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='HeldBill',
            record_id=str(held_bill.id),
            action=AuditAction.BILL_HELD,
            notes=f"Held bill tagged '{held_bill.label}'"
        )

        return Response(HeldBillSerializer(held_bill).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='resume')
    def resume(self, request, pk=None):
        shop = self.get_shop()
        held_bill = self.get_object()
        cart_data = held_bill.cart_data
        label = held_bill.label
        customer_id = str(held_bill.customer_id) if held_bill.customer_id else None

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='HeldBill',
            record_id=str(held_bill.id),
            action=AuditAction.BILL_RESUMED,
            notes=f"Resumed held bill tagged '{label}'"
        )

        held_bill.delete()

        return Response({
            'label': label,
            'customer_id': customer_id,
            'cart_data': cart_data,
            'message': f"Held bill '{label}' resumed successfully."
        }, status=status.HTTP_200_OK)


class CreditNoteViewSet(ShopContextMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = CreditNoteSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return CreditNote.objects.none()
        return CreditNote.objects.filter(shop=shop).prefetch_related('items')

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = CreateCreditNoteInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        cn = CreditNoteService.create_credit_note(
            shop=shop,
            original_bill_id=d['original_bill_id'],
            items_data=d['items'],
            refund_mode=d['refund_mode'],
            reason=d.get('reason', ''),
            user=request.user
        )
        return Response(CreditNoteSerializer(cn).data, status=status.HTTP_201_CREATED)

