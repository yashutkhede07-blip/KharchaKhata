from rest_framework import serializers
from cashbook.models import (
    CashBookDay, CashBookEntry, CashEntryType, ShiftHandover, ShiftHandoverStatus,
    Expense, ExpenseCategory, ExpensePaymentMode
)

class CashBookEntrySerializer(serializers.ModelSerializer):
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)

    class Meta:
        model = CashBookEntry
        fields = [
            'id', 'shop', 'cashbook_day', 'entry_type',
            'amount_paise', 'reason', 'created_by', 'created_by_phone',
            'created_at'
        ]
        read_only_fields = ['id', 'shop', 'cashbook_day', 'created_by', 'created_at']


class CashBookDaySerializer(serializers.ModelSerializer):
    entries = CashBookEntrySerializer(many=True, read_only=True)
    closed_by_phone = serializers.CharField(source='closed_by.phone', read_only=True)

    class Meta:
        model = CashBookDay
        fields = [
            'id', 'shop', 'date', 'opening_cash_paise',
            'expected_closing_paise', 'actual_closing_paise',
            'discrepancy_paise', 'is_closed', 'closed_at',
            'closed_by', 'closed_by_phone', 'notes', 'entries',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_at', 'updated_at']


class ShiftHandoverSerializer(serializers.ModelSerializer):
    closing_cashier_phone = serializers.CharField(source='closing_cashier.phone', read_only=True)
    opening_cashier_phone = serializers.CharField(source='opening_cashier.phone', read_only=True, default=None)

    class Meta:
        model = ShiftHandover
        fields = [
            'id', 'shop', 'closing_cashier', 'closing_cashier_phone',
            'opening_cashier', 'opening_cashier_phone',
            'expected_cash_paise', 'closing_cash_paise', 'opening_cash_paise',
            'closing_discrepancy_paise', 'handover_discrepancy_paise',
            'status', 'notes', 'created_at', 'updated_at'
        ]
        read_only_fields = [
            'id', 'shop', 'closing_cashier', 'opening_cashier',
            'expected_cash_paise', 'closing_discrepancy_paise', 'handover_discrepancy_paise',
            'status', 'created_at', 'updated_at'
        ]


class StartShiftHandoverInputSerializer(serializers.Serializer):
    closing_cash_paise = serializers.IntegerField(min_value=0)
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class CompleteShiftHandoverInputSerializer(serializers.Serializer):
    opening_cash_paise = serializers.IntegerField(min_value=0)


class ExpenseSerializer(serializers.ModelSerializer):
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    payment_mode_display = serializers.CharField(source='get_payment_mode_display', read_only=True)

    class Meta:
        model = Expense
        fields = [
            'id', 'shop', 'category', 'category_display',
            'amount_paise', 'date', 'payment_mode', 'payment_mode_display',
            'notes', 'created_by', 'created_by_phone',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_by', 'created_at', 'updated_at']


class CreateExpenseInputSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=ExpenseCategory.choices, default=ExpenseCategory.OTHER)
    amount_paise = serializers.IntegerField(min_value=1)
    date = serializers.DateField(required=False)
    payment_mode = serializers.ChoiceField(choices=ExpensePaymentMode.choices, default=ExpensePaymentMode.CASH)
    notes = serializers.CharField(required=False, allow_blank=True, default='')


