from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework import exceptions

from cashbook.models import CashBookDay, CashBookEntry, CashEntryType, ShiftHandover, ShiftHandoverStatus
from audit.models import AuditLogEntry, AuditAction
from billing.models import Bill, PaymentMode, BillStatus


class ShiftHandoverService:
    @staticmethod
    def calculate_expected_cash(shop, date=None):
        """
        Calculates expected cash in drawer for the given day:
        opening cash + cash sales + cash-in entries - cash-out entries.
        """
        if not date:
            date = timezone.now().date()

        day = CashBookDay.objects.filter(shop=shop, date=date).first()
        opening = day.opening_cash_paise if day else 0

        # Cash sales
        cash_sales = Bill.objects.filter(
            shop=shop,
            created_at__date=date,
            status=BillStatus.COMPLETED
        ).aggregate(total=Sum('cash_amount_paise'))['total'] or 0

        # Cashbook manual entries
        cash_in = 0
        cash_out = 0
        if day:
            cash_in = day.entries.filter(entry_type=CashEntryType.CASH_IN).aggregate(total=Sum('amount_paise'))['total'] or 0
            cash_out = day.entries.filter(entry_type=CashEntryType.CASH_OUT).aggregate(total=Sum('amount_paise'))['total'] or 0

        return opening + cash_sales + cash_in - cash_out

    @staticmethod
    @transaction.atomic
    def start_handover(shop, closing_user, closing_cash_paise, notes=''):
        """
        Initiates shift handover at shift close.
        Computes expected cash and discrepancy vs closing count.
        """
        expected = ShiftHandoverService.calculate_expected_cash(shop)
        closing_discrepancy = closing_cash_paise - expected

        handover = ShiftHandover.objects.create(
            shop=shop,
            closing_cashier=closing_user,
            expected_cash_paise=expected,
            closing_cash_paise=closing_cash_paise,
            closing_discrepancy_paise=closing_discrepancy,
            status=ShiftHandoverStatus.AWAITING_OPENING_COUNT,
            notes=notes.strip() if notes else ''
        )

        AuditLogEntry.objects.create(
            shop=shop,
            user=closing_user,
            model_name='ShiftHandover',
            record_id=str(handover.id),
            action=AuditAction.SHIFT_HANDOVER,
            new_values={
                'closing_cash_paise': closing_cash_paise,
                'expected_cash_paise': expected,
                'closing_discrepancy_paise': closing_discrepancy,
                'status': ShiftHandoverStatus.AWAITING_OPENING_COUNT
            },
            notes=f"Shift handover started by {closing_user.phone}: counted ₹{closing_cash_paise/100:.2f} (Expected: ₹{expected/100:.2f})"
        )

        return handover

    @staticmethod
    @transaction.atomic
    def complete_handover(handover, opening_user, opening_cash_paise):
        """
        Opening cashier records physical count.
        Flags discrepancy between opening and closing counts without auto-correcting.
        """
        if handover.status != ShiftHandoverStatus.AWAITING_OPENING_COUNT:
            raise exceptions.ValidationError(f"Cannot complete handover with status {handover.status}.")

        handover.opening_cashier = opening_user
        handover.opening_cash_paise = opening_cash_paise
        handover_discrepancy = opening_cash_paise - handover.closing_cash_paise
        handover.handover_discrepancy_paise = handover_discrepancy

        # If opening != closing count OR closing != expected, flag discrepancy
        if handover_discrepancy != 0 or handover.closing_discrepancy_paise != 0:
            handover.status = ShiftHandoverStatus.DISCREPANCY_FLAGGED
        else:
            handover.status = ShiftHandoverStatus.COMPLETED

        handover.save(update_fields=[
            'opening_cashier', 'opening_cash_paise', 'handover_discrepancy_paise',
            'status', 'updated_at'
        ])

        AuditLogEntry.objects.create(
            shop=handover.shop,
            user=opening_user,
            model_name='ShiftHandover',
            record_id=str(handover.id),
            action=AuditAction.SHIFT_HANDOVER,
            new_values={
                'opening_cash_paise': opening_cash_paise,
                'handover_discrepancy_paise': handover_discrepancy,
                'status': handover.status
            },
            notes=f"Shift handover completed by {opening_user.phone}: status={handover.status}"
        )

        return handover
