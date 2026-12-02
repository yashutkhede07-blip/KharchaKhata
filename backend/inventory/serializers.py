from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from django.db.models import Sum
from rest_framework import serializers
from inventory.models import (
    Category, Item, ItemVariant, StockLedgerEntry, StockMovementReason, ProductPriceHistory,
    StockAdjustmentRequest, PhysicalStockAudit, PhysicalStockAuditItem
)

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'shop', 'name', 'display_order', 'icon', 'created_at', 'updated_at']
        read_only_fields = ['id', 'shop', 'created_at', 'updated_at']


class ProductPriceHistorySerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    variant_name = serializers.CharField(source='variant.name', read_only=True, default=None)
    changed_by_phone = serializers.CharField(source='changed_by.phone', read_only=True, default=None)

    class Meta:
        model = ProductPriceHistory
        fields = [
            'id', 'shop', 'item', 'item_name', 'variant', 'variant_name',
            'old_price_paise', 'new_price_paise', 'changed_by', 'changed_by_phone',
            'notes', 'created_at'
        ]
        read_only_fields = ['id', 'shop', 'created_at']


class ItemVariantSerializer(serializers.ModelSerializer):
    effective_selling_price_paise = serializers.IntegerField(read_only=True)
    effective_cost_price_paise = serializers.IntegerField(read_only=True)
    current_stock = serializers.SerializerMethodField()

    class Meta:
        model = ItemVariant
        fields = [
            'id', 'shop', 'item', 'name', 'selling_price_paise',
            'cost_price_paise', 'mrp_paise', 'barcode', 'is_active',
            'effective_selling_price_paise', 'effective_cost_price_paise',
            'current_stock', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'item', 'created_at', 'updated_at']

    def get_current_stock(self, obj):
        res = obj.stock_movements.aggregate(total=Sum('quantity_delta'))['total']
        return res or 0

    def get_stick_breakdown(self, obj):
        from inventory.models import ProductCategory
        if obj.category_name != ProductCategory.CIGARETTE:
            return None
        total = obj.stock_movements.aggregate(total=Sum('quantity_delta'))['total'] or 0
        return obj.breakdown_sticks(total)


class ItemSerializer(serializers.ModelSerializer):
    name = serializers.CharField(required=False, allow_blank=True)
    name_en = serializers.CharField(required=False, allow_blank=True)
    category_title = serializers.CharField(source='category.name', read_only=True)
    variants = ItemVariantSerializer(many=True, read_only=True)
    current_stock = serializers.SerializerMethodField()
    stick_breakdown = serializers.SerializerMethodField()

    class Meta:
        model = Item
        fields = [
            'id', 'shop', 'category', 'category_title', 'category_name',
            'name', 'name_en', 'name_hi', 'brand', 'variant_flavor', 'pack_size',
            'barcode', 'selling_price_paise', 'cost_price_paise', 'mrp_paise',
            'gst_rate', 'hsn_code', 'is_active', 'seeded_legacy', 'is_quick_add', 'quick_add_order',
            'low_stock_threshold', 'unit', 'pieces_per_pack',
            'sticks_per_pack', 'packs_per_box', 'low_stock_threshold_boxes',
            'variants', 'current_stock', 'stick_breakdown', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'shop', 'created_at', 'updated_at']

    def to_internal_value(self, data):
        mutable = data.copy() if hasattr(data, 'copy') else dict(data)
        for rupee_key, paise_key in (
            ('selling_price', 'selling_price_paise'),
            ('cost_price', 'cost_price_paise'),
            ('mrp', 'mrp_paise'),
        ):
            if rupee_key in mutable and paise_key not in mutable:
                raw_val = mutable.pop(rupee_key)
                if raw_val in (None, ''):
                    if paise_key == 'mrp_paise':
                        mutable[paise_key] = None
                else:
                    try:
                        mutable[paise_key] = int(
                            (Decimal(str(raw_val)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
                        )
                    except (InvalidOperation, ValueError, TypeError):
                        raise serializers.ValidationError({rupee_key: f"Invalid rupee amount for {rupee_key}."})
        return super().to_internal_value(mutable)

    def validate(self, attrs):
        if not attrs.get('name') and not attrs.get('name_en') and not self.instance:
            raise serializers.ValidationError({"name": "Product name (English) is required."})
        if not attrs.get('name') and attrs.get('name_en'):
            attrs['name'] = attrs['name_en']
        elif attrs.get('name') and not attrs.get('name_en'):
            attrs['name_en'] = attrs['name']

        # Validate barcode uniqueness per shop cleanly before DB constraint
        barcode = attrs.get('barcode', '').strip()
        if barcode:
            request = self.context.get('request')
            shop = getattr(self.instance, 'shop', None)
            if not shop and request:
                from shops.models import Shop, ShopMember
                shop_id = request.query_params.get('shop_id') or request.data.get('shop')
                if shop_id:
                    shop = Shop.objects.filter(id=shop_id).first()
                if not shop and hasattr(request, 'user') and request.user.is_authenticated:
                    member = ShopMember.objects.filter(user=request.user).first()
                    shop = member.shop if member else Shop.objects.filter(owner=request.user).first()
            if shop:
                qs = Item.objects.filter(shop=shop, barcode=barcode)
                if self.instance:
                    qs = qs.exclude(id=self.instance.id)
                if qs.exists():
                    raise serializers.ValidationError({"barcode": f"Barcode '{barcode}' already exists in this shop."})

        return attrs

    def get_current_stock(self, obj):
        res = obj.stock_movements.aggregate(total=Sum('quantity_delta'))['total']
        return res or 0

    def get_stick_breakdown(self, obj):
        from inventory.models import ProductCategory
        if obj.category_name != ProductCategory.CIGARETTE:
            return None
        total = obj.stock_movements.aggregate(total=Sum('quantity_delta'))['total'] or 0
        return obj.breakdown_sticks(total)


class StockLedgerEntrySerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    variant_name = serializers.CharField(source='variant.name', read_only=True)
    created_by_phone = serializers.CharField(source='created_by.phone', read_only=True)

    class Meta:
        model = StockLedgerEntry
        fields = [
            'id', 'shop', 'item', 'item_name', 'variant', 'variant_name',
            'quantity_delta', 'reason', 'unit_cost_paise', 'reference_id',
            'notes', 'created_by', 'created_by_phone', 'created_at'
        ]
        read_only_fields = ['id', 'created_at', 'created_by']


class StockAdjustmentSerializer(serializers.Serializer):
    item = serializers.UUIDField()
    variant = serializers.UUIDField(required=False, allow_null=True)
    quantity_delta = serializers.IntegerField()
    reason = serializers.ChoiceField(choices=StockMovementReason.choices)
    unit_cost_paise = serializers.IntegerField(default=0, min_value=0)
    reference_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class StockAdjustmentRequestSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    variant_name = serializers.CharField(source='variant.name', read_only=True, default=None)
    requested_by_phone = serializers.CharField(source='requested_by.phone', read_only=True)
    reviewed_by_phone = serializers.CharField(source='reviewed_by.phone', read_only=True, default=None)

    class Meta:
        model = StockAdjustmentRequest
        fields = [
            'id', 'shop', 'item', 'item_name', 'variant', 'variant_name',
            'quantity_delta', 'reason', 'notes', 'status',
            'requested_by', 'requested_by_phone', 'reviewed_by', 'reviewed_by_phone',
            'reviewed_at', 'rejection_reason', 'created_at'
        ]
        read_only_fields = [
            'id', 'shop', 'status', 'requested_by', 'requested_by_phone',
            'reviewed_by', 'reviewed_by_phone', 'reviewed_at', 'rejection_reason', 'created_at'
        ]


class CreateStockAdjustmentInputSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    variant_id = serializers.UUIDField(required=False, allow_null=True)
    quantity_delta = serializers.IntegerField()
    reason = serializers.ChoiceField(choices=[
        (StockMovementReason.DAMAGE, 'DAMAGE'),
        (StockMovementReason.THEFT, 'THEFT'),
        (StockMovementReason.ADJUSTMENT_COUNT, 'ADJUSTMENT_COUNT'),
    ])
    notes = serializers.CharField(min_length=3, max_length=500)


class PhysicalStockAuditItemSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source='item.name', read_only=True)
    variant_name = serializers.CharField(source='variant.name', read_only=True, default=None)

    class Meta:
        model = PhysicalStockAuditItem
        fields = [
            'id', 'item', 'item_name', 'variant', 'variant_name',
            'system_quantity', 'counted_quantity', 'variance_quantity'
        ]
        read_only_fields = fields


class PhysicalStockAuditSerializer(serializers.ModelSerializer):
    items = PhysicalStockAuditItemSerializer(many=True, read_only=True)
    started_by_phone = serializers.CharField(source='started_by.phone', read_only=True)
    approved_by_phone = serializers.CharField(source='approved_by.phone', read_only=True, default=None)

    class Meta:
        model = PhysicalStockAudit
        fields = [
            'id', 'shop', 'status', 'notes', 'started_by', 'started_by_phone',
            'approved_by', 'approved_by_phone', 'approved_at', 'items', 'created_at'
        ]
        read_only_fields = ['id', 'shop', 'status', 'started_by', 'approved_by', 'approved_at', 'created_at']


class CreatePhysicalStockAuditInputSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default='')
    items = serializers.ListField(child=serializers.DictField(), min_length=1)

