from rest_framework import serializers
from products.models import Product


class ProductSerializer(serializers.ModelSerializer):
    """
    DRF Serializer for Product model with integer paise validation
    and shop-scoped barcode uniqueness check.
    """
    selling_price_rupees = serializers.SerializerMethodField(read_only=True)
    cost_price_rupees = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Product
        fields = [
            'id',
            'shop_id',
            'name_en',
            'name_hi',
            'category',
            'selling_price_paise',
            'cost_price_paise',
            'selling_price_rupees',
            'cost_price_rupees',
            'barcode',
            'is_active',
            'deleted_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'deleted_at', 'created_at', 'updated_at']

    def get_selling_price_rupees(self, obj) -> float:
        return obj.selling_price_paise / 100.0

    def get_cost_price_rupees(self, obj) -> float:
        return obj.cost_price_paise / 100.0

    def validate_selling_price_paise(self, value):
        if not isinstance(value, int) or value < 0:
            raise serializers.ValidationError("Selling price in paise must be a non-negative integer.")
        return value

    def validate_cost_price_paise(self, value):
        if not isinstance(value, int) or value < 0:
            raise serializers.ValidationError("Cost price in paise must be a non-negative integer.")
        return value

    def validate(self, attrs):
        barcode = attrs.get('barcode', getattr(self.instance, 'barcode', ''))
        shop_id = attrs.get('shop_id', getattr(self.instance, 'shop_id', None))

        if barcode and shop_id:
            qs = Product.objects.filter(
                shop_id=shop_id,
                barcode=barcode,
                deleted_at__isnull=True
            )
            if self.instance:
                qs = qs.exclude(id=self.instance.id)
            if qs.exists():
                raise serializers.ValidationError({
                    'barcode': f"Product with barcode '{barcode}' already exists for this shop."
                })

        return attrs
