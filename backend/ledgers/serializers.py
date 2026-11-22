import urllib.parse
from datetime import timedelta
from django.utils import timezone
from django.db.models import Sum, Q
from rest_framework import serializers
from ledgers.models import (
    Customer, CustomerLedgerEntry, CustomerEntryType,
    Supplier, SupplierLedgerEntry, SupplierEntryType, PaymentMode
)
from common.phone import normalize_e164_indian_phone, mask_phone, build_wa_me_url


def _get_role_for_request(request, shop):
    """Return 'CASHIER', 'MANAGER', or 'OWNER' for the requesting user in this shop."""
    if request is None:
        return None
    try:
        from shops.models import ShopMember, Role
        if hasattr(shop, 'owner') and shop.owner == request.user:
            return 'OWNER'
        member = ShopMember.objects.filter(shop=shop, user=request.user).first()
        if member:
            return member.role
    except Exception:
        pass
    return None


class CustomerLedgerEntrySerializer(serializers.ModelSerializer):
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)

    class Meta:
        model = CustomerLedgerEntry
        fields = [
            'id', 'shop', 'customer', 'entry_type', 'amount_paise',
            'payment_mode', 'notes', 'reference_id', 'allocations', 'created_by',
            'created_by_phone', 'created_at'
        ]
        read_only_fields = ['id', 'shop', 'customer', 'created_by', 'created_at']


class CustomerSerializer(serializers.ModelSerializer):
    balance_paise = serializers.SerializerMethodField()
    oldest_unpaid_days = serializers.SerializerMethodField()
    is_phone_masked = serializers.SerializerMethodField()
    wa_me_url = serializers.SerializerMethodField()

    class Meta:
        model = Customer
        fields = [
            'id', 'shop', 'name', 'phone', 'notes',
            'credit_limit_paise', 'balance_paise',
            'oldest_unpaid_days', 'is_phone_masked', 'wa_me_url',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_at', 'updated_at']

    def validate_phone(self, value):
        if not value or not value.strip():
            return ''
        try:
            return normalize_e164_indian_phone(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))

    def get_balance_paise(self, obj):
        res = obj.ledger_entries.aggregate(
            credits=Sum('amount_paise', filter=Q(entry_type=CustomerEntryType.CREDIT_GIVEN)),
            payments=Sum('amount_paise', filter=Q(entry_type__in=[CustomerEntryType.PAYMENT_RECEIVED, CustomerEntryType.CREDIT_NOTE]))
        )
        credits = res['credits'] or 0
        payments = res['payments'] or 0
        return credits - payments

    def get_oldest_unpaid_days(self, obj):
        balance = self.get_balance_paise(obj)
        if balance <= 0:
            return 0
        oldest_entry = obj.ledger_entries.filter(entry_type=CustomerEntryType.CREDIT_GIVEN).order_by('created_at').first()
        if oldest_entry:
            return (timezone.now() - oldest_entry.created_at).days
        return 0

    def get_is_phone_masked(self, obj):
        request = self.context.get('request')
        role = _get_role_for_request(request, obj.shop)
        if role is None:
            return False
        try:
            from shops.models import Role
            return role == Role.CASHIER
        except Exception:
            return role == 'CASHIER'

    def get_wa_me_url(self, obj):
        if not obj.phone:
            return None
        balance = self.get_balance_paise(obj)
        amount_rs = f"{balance / 100:.2f}"
        msg = (
            f"Namaste {obj.name}, aapka {obj.shop.name} par kul baki "
            f"Rs {amount_rs} hai. Kripya bhugtan karein. Dhanyawad!"
        )
        return build_wa_me_url(obj.phone, msg)

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        request = self.context.get('request')
        role = _get_role_for_request(request, instance.shop)
        try:
            from shops.models import Role
            is_cashier = (role == Role.CASHIER)
        except Exception:
            is_cashier = (role == 'CASHIER')

        if is_cashier and representation.get('phone'):
            representation['phone'] = mask_phone(representation['phone'])
        return representation


class SupplierLedgerEntrySerializer(serializers.ModelSerializer):
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)

    class Meta:
        model = SupplierLedgerEntry
        fields = [
            'id', 'shop', 'supplier', 'entry_type', 'amount_paise',
            'bill_number', 'bill_date', 'payment_mode', 'notes',
            'created_by', 'created_by_phone', 'created_at'
        ]
        read_only_fields = ['id', 'shop', 'supplier', 'created_by', 'created_at']


class SupplierSerializer(serializers.ModelSerializer):
    balance_paise = serializers.SerializerMethodField()
    is_phone_masked = serializers.SerializerMethodField()

    class Meta:
        model = Supplier
        fields = [
            'id', 'shop', 'name', 'phone', 'address',
            'gstin', 'balance_paise', 'is_phone_masked', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_at', 'updated_at']

    def validate_phone(self, value):
        if not value or not value.strip():
            return ''
        try:
            return normalize_e164_indian_phone(value)
        except ValueError as e:
            raise serializers.ValidationError(str(e))

    def get_balance_paise(self, obj):
        res = obj.ledger_entries.aggregate(
            bills=Sum('amount_paise', filter=Q(entry_type=SupplierEntryType.PURCHASE_BILL)),
            payments=Sum('amount_paise', filter=Q(entry_type=SupplierEntryType.PAYMENT_MADE))
        )
        bills = res['bills'] or 0
        payments = res['payments'] or 0
        return bills - payments

    def get_is_phone_masked(self, obj):
        request = self.context.get('request')
        role = _get_role_for_request(request, obj.shop)
        try:
            from shops.models import Role
            return role == Role.CASHIER
        except Exception:
            return role == 'CASHIER'

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        request = self.context.get('request')
        role = _get_role_for_request(request, instance.shop)
        try:
            from shops.models import Role
            is_cashier = (role == Role.CASHIER)
        except Exception:
            is_cashier = (role == 'CASHIER')

        if is_cashier and representation.get('phone'):
            representation['phone'] = mask_phone(representation['phone'])
        return representation
