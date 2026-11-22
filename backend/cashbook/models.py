from django.db import models
from django.conf import settings
from common.models import ShopScopedModel, UUIDModel, TimeStampedModel

class CashBookDay(ShopScopedModel):
    date = models.DateField(db_index=True)
    opening_cash_paise = models.BigIntegerField(default=0)
    expected_closing_paise = models.BigIntegerField(default=0)
    actual_closing_paise = models.BigIntegerField(null=True, blank=True)
    discrepancy_paise = models.BigIntegerField(default=0)
    is_closed = models.BooleanField(default=False)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='cashbook_days_closed'
    )
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-date']
        unique_together = ('shop', 'date')

    def __str__(self):
        status = "Closed" if self.is_closed else "Open"
        return f"{self.shop.name} - {self.date} ({status})"


class CashEntryType(models.TextChoices):
    CASH_IN = 'CASH_IN', 'Cash In (Deposit)'
    CASH_OUT = 'CASH_OUT', 'Cash Out (Expense/Withdrawal)'


class CashBookEntry(ShopScopedModel):
    cashbook_day = models.ForeignKey(
        CashBookDay,
        on_delete=models.CASCADE,
        related_name='entries'
    )
    entry_type = models.CharField(max_length=20, choices=CashEntryType.choices)
    amount_paise = models.BigIntegerField()
    reason = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='cashbook_entries_created'
    )

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        sign = "+" if self.entry_type == CashEntryType.CASH_IN else "-"
        return f"{sign}₹{self.amount_paise / 100:.2f} ({self.reason})"


class ShiftHandoverStatus(models.TextChoices):
    AWAITING_OPENING_COUNT = 'AWAITING_OPENING_COUNT', 'Awaiting Opening Count'
    COMPLETED = 'COMPLETED', 'Completed & Verified'
    DISCREPANCY_FLAGGED = 'DISCREPANCY_FLAGGED', 'Discrepancy Flagged'


class ShiftHandover(ShopScopedModel):
    """
    SHFT-01: Shift handover records closing cashier cash count and opening cashier cash count.
    Discrepancies are flagged and never auto-corrected.
    """
    closing_cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='shifts_closed'
    )
    opening_cashier = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='shifts_opened'
    )
    expected_cash_paise = models.BigIntegerField(default=0)
    closing_cash_paise = models.BigIntegerField()
    opening_cash_paise = models.BigIntegerField(null=True, blank=True)
    closing_discrepancy_paise = models.BigIntegerField(default=0, help_text="closing_cash - expected_cash")
    handover_discrepancy_paise = models.BigIntegerField(default=0, help_text="opening_cash - closing_cash")
    status = models.CharField(
        max_length=30,
        choices=ShiftHandoverStatus.choices,
        default=ShiftHandoverStatus.AWAITING_OPENING_COUNT
    )
    notes = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Shift Handover {self.id.hex[:8]} - {self.closing_cashier.phone} ({self.status})"


class ExpenseCategory(models.TextChoices):
    RENT = 'RENT', 'Rent'
    UTILITIES = 'UTILITIES', 'Electricity / Water / Gas'
    SALARY = 'SALARY', 'Staff Salary / Wages'
    SUPPLIES = 'SUPPLIES', 'Shop Supplies / Packaging'
    TEA_SNACKS = 'TEA_SNACKS', 'Tea & Refreshments'
    REPAIRS = 'REPAIRS', 'Repairs & Maintenance'
    TRANSPORT = 'TRANSPORT', 'Transport / Delivery'
    OTHER = 'OTHER', 'Other Expense'


class ExpensePaymentMode(models.TextChoices):
    CASH = 'CASH', 'Cash'
    UPI = 'UPI', 'UPI'
    BANK_TRANSFER = 'BANK_TRANSFER', 'Bank Transfer'
    CHEQUE = 'CHEQUE', 'Cheque'
    OTHER = 'OTHER', 'Other'


class Expense(ShopScopedModel):
    """
    EXPN-01: Shop expenses tracking.
    Feeds daily/weekly/monthly P&L profit reports (deducted from gross profit).
    """
    category = models.CharField(max_length=50, choices=ExpenseCategory.choices, default=ExpenseCategory.OTHER)
    amount_paise = models.BigIntegerField(help_text="Amount in paise (integer)")
    date = models.DateField(db_index=True)
    payment_mode = models.CharField(
        max_length=30,
        choices=ExpensePaymentMode.choices,
        default=ExpensePaymentMode.CASH
    )
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='expenses_created'
    )

    class Meta:
        ordering = ['-date', '-created_at']
        indexes = [
            models.Index(fields=['shop', 'date']),
            models.Index(fields=['shop', 'category']),
        ]

    def __str__(self):
        return f"{self.category} ₹{self.amount_paise / 100:.2f} on {self.date}"


