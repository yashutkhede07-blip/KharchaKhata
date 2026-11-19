from rest_framework import viewsets, status
from rest_framework.response import Response
from rest_framework.decorators import action
from products.models import Product
from products.serializers import ProductSerializer


class ProductViewSet(viewsets.ModelViewSet):
    """
    ModelViewSet for Product with automatic soft delete on destroy
    and shop filtering.
    """
    serializer_class = ProductSerializer

    def get_queryset(self):
        qs = Product.objects.all()

        # By default, exclude soft-deleted products unless include_deleted=true
        include_deleted = self.request.query_params.get('include_deleted', '').lower() == 'true'
        if not include_deleted:
            qs = qs.filter(deleted_at__isnull=True)

        shop_id = self.request.query_params.get('shop_id')
        if shop_id:
            qs = qs.filter(shop_id=shop_id)

        category = self.request.query_params.get('category')
        if category:
            qs = qs.filter(category=category)

        barcode = self.request.query_params.get('barcode')
        if barcode:
            qs = qs.filter(barcode=barcode)

        return qs

    def perform_destroy(self, instance):
        """Soft delete the product instance."""
        instance.soft_delete()

    @action(detail=True, methods=['post'])
    def restore(self, request, pk=None):
        """Restore a soft-deleted product."""
        product = Product.objects.filter(pk=pk).first()
        if not product:
            return Response({'error': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)
        product.is_active = True
        product.deleted_at = None
        product.save(update_fields=['is_active', 'deleted_at', 'updated_at'])
        serializer = self.get_serializer(product)
        return Response(serializer.data, status=status.HTTP_200_OK)
