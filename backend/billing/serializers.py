from rest_framework import serializers
from billing.models import Bill, BillItem, HeldBill, CreditNote, CreditNoteItem, PaymentMode, BillStatus, RefundMode
from inventory.models import Item, ItemVariant
from common.phone import mask_phone, build_wa_me_url


def _is_cashier(request, shop):
    """Return True if the requesting user is a CASHIER for this shop."""
    if request is None or shop is None:
        return False
    try:
        from shops.models import ShopMember, Role
        if hasattr(shop, 'owner') and shop.owner == request.user:
            return False
        member = ShopMember.objects.filter(shop=shop, user=request.user).first()
        return member is not None and member.role == Role.CASHIER
    except Exception:
        return False


class BillItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = BillItem
        fields = [
            'id', 'item', 'variant', 'item_name', 'quantity',
            'unit_price_paise', 'discount_paise', 'discount_percent',
            'discount_reason', 'subtotal_paise'
        ]
        read_only_fields = ['id', 'subtotal_paise']


class BillItemInputSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    quantity = serializers.IntegerField(min_value=1, default=1)
    unit_price_paise = serializers.IntegerField(required=False, min_value=0)
    discount_paise = serializers.IntegerField(required=False, default=0, min_value=0)
    discount_percent = serializers.DecimalField(required=False, max_digits=5, decimal_places=2, default=0.0)
    discount_reason = serializers.CharField(required=False, allow_blank=True, default='')


class BillSerializer(serializers.ModelSerializer):
    items = BillItemSerializer(many=True, read_only=True)
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)
    wa_me_url = serializers.SerializerMethodField()

    class Meta:
        model = Bill
        fields = [
            'id', 'shop', 'bill_number', 'device_id', 'local_sequence',
            'customer', 'customer_name', 'total_amount_paise', 'discount_paise',
            'tax_paise', 'final_amount_paise', 'payment_mode',
            'cash_amount_paise', 'upi_amount_paise', 'udhaar_amount_paise',
            'status', 'notes', 'created_by', 'created_by_phone',
            'cancelled_at', 'cancelled_by', 'cancellation_reason',
            'reprint_count', 'resend_count', 'has_stock_conflict',
            'items', 'wa_me_url', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_by', 'created_at', 'updated_at']

    def get_wa_me_url(self, obj):
        """Build wa.me link for bill sharing if customer has a phone."""
        if not obj.customer or not obj.customer.phone:
            return None
        amount_rs = f"{obj.final_amount_paise / 100:.2f}"
        msg = (
            f"Namaste {obj.customer.name}, aapka bill #{obj.bill_number} "
            f"Rs {amount_rs} hai. Dhanyawad! - {obj.shop.name}"
        )
        return build_wa_me_url(obj.customer.phone, msg)

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        request = self.context.get('request')
        # Mask created_by_phone for cashiers (PHON-05)
        if _is_cashier(request, instance.shop):
            if representation.get('created_by_phone'):
                representation['created_by_phone'] = mask_phone(representation['created_by_phone'])
        return representation


class CreateBillInputSerializer(serializers.Serializer):
    bill_number = serializers.CharField(max_length=100, required=False)
    device_id = serializers.CharField(max_length=50, default='COUNTER1')
    local_sequence = serializers.IntegerField(required=False)
    customer_id = serializers.UUIDField(required=False, allow_null=True)
    items = BillItemInputSerializer(many=True)
    discount_paise = serializers.IntegerField(default=0, min_value=0)
    tax_paise = serializers.IntegerField(default=0, min_value=0)
    payment_mode = serializers.ChoiceField(choices=PaymentMode.choices)
    cash_amount_paise = serializers.IntegerField(default=0, min_value=0)
    upi_amount_paise = serializers.IntegerField(default=0, min_value=0)
    udhaar_amount_paise = serializers.IntegerField(default=0, min_value=0)
    notes = serializers.CharField(required=False, allow_blank=True)
    owner_pin = serializers.CharField(required=False, allow_blank=True)

    def validate(self, data):
        items = data.get('items', [])
        if not items:
            raise serializers.ValidationError("At least one item is required in the bill.")

        payment_mode = data.get('payment_mode')
        customer_id = data.get('customer_id')

        if payment_mode == PaymentMode.UDHAAR and not customer_id:
            raise serializers.ValidationError("Customer is mandatory for Udhaar payment.")

        if payment_mode == PaymentMode.SPLIT:
            udhaar = data.get('udhaar_amount_paise', 0)
            if udhaar > 0 and not customer_id:
                raise serializers.ValidationError("Customer is mandatory when Udhaar is included in Split payment.")

        return data


class CancelBillInputSerializer(serializers.Serializer):
    owner_pin = serializers.CharField(max_length=50)
    reason = serializers.CharField(min_length=3, max_length=500)


class HeldBillSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source='customer.name', read_only=True)
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)

    class Meta:
        model = HeldBill
        fields = [
            'id', 'shop', 'device_id', 'label', 'customer', 'customer_name',
            'cart_data', 'notes', 'created_by', 'created_by_phone',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_by', 'created_at', 'updated_at']


class CreateHeldBillInputSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=100)
    device_id = serializers.CharField(max_length=50, default='COUNTER1')
    customer_id = serializers.UUIDField(required=False, allow_null=True)
    cart_data = serializers.ListField(child=serializers.DictField())
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class CreditNoteItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = CreditNoteItem
        fields = ['id', 'bill_item', 'item', 'variant', 'item_name', 'quantity', 'unit_price_paise', 'subtotal_paise']


class CreditNoteSerializer(serializers.ModelSerializer):
    items = CreditNoteItemSerializer(many=True, read_only=True)

    class Meta:
        model = CreditNote
        fields = [
            'id', 'shop', 'credit_note_number', 'original_bill', 'customer',
            'refund_mode', 'total_amount_paise', 'reason', 'created_by', 'created_at', 'items'
        ]
        read_only_fields = ['id', 'shop', 'credit_note_number', 'created_by', 'created_at']


class CreateCreditNoteInputSerializer(serializers.Serializer):
    original_bill_id = serializers.UUIDField()
    refund_mode = serializers.ChoiceField(choices=RefundMode.choices, default=RefundMode.CASH)
    reason = serializers.CharField(required=False, allow_blank=True, default='')
    items = serializers.ListField(child=serializers.DictField(), min_length=1)

