from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status, permissions, exceptions
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.decorators import action

from shops.models import Shop, ShopMember, Role
from inventory.models import (
    Category, Item, ItemVariant, StockLedgerEntry, ProductPriceHistory, StockMovementReason,
    StockAdjustmentRequest, PhysicalStockAudit, PhysicalStockAuditItem
)
from inventory.serializers import (
    CategorySerializer, ItemSerializer, ItemVariantSerializer,
    StockLedgerEntrySerializer, StockAdjustmentSerializer, ProductPriceHistorySerializer,
    StockAdjustmentRequestSerializer, CreateStockAdjustmentInputSerializer,
    PhysicalStockAuditSerializer, CreatePhysicalStockAuditInputSerializer
)
from inventory.services import StockService, StockAdjustmentService, StockAuditService
from inventory.reports import InventoryReportService
from inventory.permissions import IsInventoryManagerOrOwner
from inventory.import_service import ProductImportParser
from audit.models import AuditLogEntry, AuditAction


from common.mixins import ShopContextMixin


class CategoryViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = CategorySerializer
    permission_classes = [permissions.IsAuthenticated, IsInventoryManagerOrOwner]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return Category.objects.none()
        return Category.objects.filter(shop=shop)

    def perform_create(self, serializer):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can create categories.")
        serializer.save(shop=shop)

    def perform_update(self, serializer):
        shop = serializer.instance.shop
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can update categories.")
        serializer.save()

    def perform_destroy(self, instance):
        if not self.check_manager_or_owner(instance.shop):
            raise exceptions.PermissionDenied("Only managers and owners can delete categories.")
        instance.delete()


class ItemViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = ItemSerializer
    permission_classes = [permissions.IsAuthenticated, IsInventoryManagerOrOwner]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return Item.objects.none()

        qs = Item.objects.filter(shop=shop)
        if self.request.query_params.get('include_legacy') != 'true':
            qs = qs.filter(seeded_legacy=False)
        category_id = self.request.query_params.get('category')
        if category_id:
            qs = qs.filter(category_id=category_id)

        category_name = self.request.query_params.get('category_name')
        if category_name:
            qs = qs.filter(category_name__iexact=category_name)

        search = self.request.query_params.get('search')
        if search:
            from django.db.models import Q
            qs = qs.filter(
                Q(name__icontains=search) |
                Q(name_en__icontains=search) |
                Q(name_hi__icontains=search) |
                Q(brand__icontains=search)
            )

        barcode = self.request.query_params.get('barcode')
        if barcode:
            qs = qs.filter(barcode=barcode)

        active = self.request.query_params.get('active')
        if active is not None:
            qs = qs.filter(is_active=(active.lower() in ['true', '1']))

        quick_add = self.request.query_params.get('quick_add')
        if quick_add is not None:
            qs = qs.filter(is_quick_add=(quick_add.lower() in ['true', '1'])).order_by('quick_add_order', 'name')

        return qs

    def perform_create(self, serializer):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can create items.")
        serializer.save(shop=shop)

    def perform_update(self, serializer):
        shop = serializer.instance.shop
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can update items.")

        old_price = serializer.instance.selling_price_paise
        item = serializer.save()
        new_price = item.selling_price_paise

        # Price history logging (PROD-05)
        if old_price != new_price:
            ProductPriceHistory.objects.create(
                shop=shop,
                item=item,
                old_price_paise=old_price,
                new_price_paise=new_price,
                changed_by=self.request.user if self.request.user.is_authenticated else None,
                notes=self.request.data.get('price_change_note', 'Price updated via API')
            )
            # AUDT-05: Price change audit log
            AuditLogEntry.objects.create(
                shop=shop,
                user=self.request.user if self.request.user.is_authenticated else None,
                model_name='Item',
                record_id=str(item.id),
                action=AuditAction.PRICE_CHANGED,
                old_values={'selling_price_paise': old_price},
                new_values={'selling_price_paise': new_price},
                notes=self.request.data.get('price_change_note', f'Price updated from {old_price} to {new_price}')
            )

    def perform_destroy(self, instance):
        if not self.check_manager_or_owner(instance.shop):
            raise exceptions.PermissionDenied("Only managers and owners can delete items.")
        # PROD-06: delete() automatically soft-deactivates if sold
        instance.delete()

    @action(detail=True, methods=['get'])
    def stock(self, request, pk=None):
        item = self.get_object()
        variant_id = request.query_params.get('variant_id')
        current_stock = StockService.get_current_stock(item.id, variant_id=variant_id)
        data = {'item_id': item.id, 'current_stock': current_stock}
        if item.category_name == 'Cigarette':
            data['stick_breakdown'] = item.breakdown_sticks(current_stock)
        return Response(data)

    @action(detail=True, methods=['post'], url_path='cigarette-purchase')
    def cigarette_purchase(self, request, pk=None):
        item = self.get_object()
        if not self.check_manager_or_owner(item.shop):
            raise exceptions.PermissionDenied("Only managers and owners can record cigarette purchases.")
        boxes = int(request.data.get('boxes', 0))
        packs = int(request.data.get('packs', 0))
        sticks = int(request.data.get('sticks', 0))
        unit_cost = int(request.data.get('unit_cost_paise', item.cost_price_paise or 0))
        entry = StockService.record_cigarette_purchase(
            shop=item.shop,
            item=item,
            boxes=boxes,
            packs=packs,
            sticks=sticks,
            user=request.user,
            unit_cost_paise=unit_cost,
            notes=request.data.get('notes', '')
        )
        total_stock = StockService.get_current_stock(item.id)
        return Response({
            'detail': 'Purchase recorded successfully.',
            'entry_id': str(entry.id),
            'quantity_delta': entry.quantity_delta,
            'current_stock': total_stock,
            'stick_breakdown': item.breakdown_sticks(total_stock)
        }, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='cigarette-sale')
    def cigarette_sale(self, request, pk=None):
        item = self.get_object()
        boxes = int(request.data.get('boxes', 0))
        packs = int(request.data.get('packs', 0))
        sticks = int(request.data.get('sticks', 0))
        entry = StockService.sell_cigarette(
            shop=item.shop,
            item=item,
            boxes=boxes,
            packs=packs,
            sticks=sticks,
            user=request.user,
            reference_id=request.data.get('reference_id', ''),
            notes=request.data.get('notes', '')
        )
        total_stock = StockService.get_current_stock(item.id)
        return Response({
            'detail': 'Sale recorded successfully.',
            'entry_id': str(entry.id),
            'quantity_delta': entry.quantity_delta,
            'current_stock': total_stock,
            'stick_breakdown': item.breakdown_sticks(total_stock)
        }, status=status.HTTP_200_OK)

    @action(detail=True, methods=['get'], url_path='price-history')
    def price_history(self, request, pk=None):
        item = self.get_object()
        history = ProductPriceHistory.objects.filter(item=item).order_by('-created_at')
        serializer = ProductPriceHistorySerializer(history, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=['post'], url_path='reorder-quick-items')
    def reorder_quick_items(self, request):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only managers and owners can reorder quick items.")

        items_data = request.data.get('items', [])
        with transaction.atomic():
            for entry in items_data:
                item_id = entry.get('id')
                order = entry.get('order', 0)
                Item.objects.filter(id=item_id, shop=shop).update(
                    is_quick_add=True,
                    quick_add_order=order
                )

        quick_items = Item.objects.filter(shop=shop, is_quick_add=True).order_by('quick_add_order', 'name')
        return Response(ItemSerializer(quick_items, many=True).data)


class ItemVariantViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = ItemVariantSerializer
    permission_classes = [permissions.IsAuthenticated, IsInventoryManagerOrOwner]

    def get_queryset(self):
        item_id = self.kwargs.get('item_pk')
        if item_id:
            return ItemVariant.objects.filter(item_id=item_id)
        shop = self.get_shop()
        if not shop:
            return ItemVariant.objects.none()
        return ItemVariant.objects.filter(shop=shop)

    def perform_create(self, serializer):
        item = get_object_or_404(Item, id=self.kwargs.get('item_pk'))
        if not self.check_manager_or_owner(item.shop):
            raise exceptions.PermissionDenied("Only managers and owners can create variants.")
        serializer.save(item=item, shop=item.shop)

    def perform_update(self, serializer):
        if not self.check_manager_or_owner(serializer.instance.shop):
            raise exceptions.PermissionDenied("Only managers and owners can update variants.")

        old_price = serializer.instance.selling_price_paise
        variant = serializer.save()
        new_price = variant.selling_price_paise

        if old_price != new_price and new_price is not None:
            ProductPriceHistory.objects.create(
                shop=variant.shop,
                item=variant.item,
                variant=variant,
                old_price_paise=old_price or variant.item.selling_price_paise,
                new_price_paise=new_price,
                changed_by=self.request.user if self.request.user.is_authenticated else None,
                notes=self.request.data.get('price_change_note', 'Variant price updated')
            )
            # AUDT-05: Variant price change audit log
            AuditLogEntry.objects.create(
                shop=variant.shop,
                user=self.request.user if self.request.user.is_authenticated else None,
                model_name='ItemVariant',
                record_id=str(variant.id),
                action=AuditAction.PRICE_CHANGED,
                old_values={'selling_price_paise': old_price or variant.item.selling_price_paise},
                new_values={'selling_price_paise': new_price},
                notes=self.request.data.get('price_change_note', f'Variant price updated to {new_price}')
            )

    def perform_destroy(self, instance):
        if not self.check_manager_or_owner(instance.shop):
            raise exceptions.PermissionDenied("Only managers and owners can delete variants.")
        instance.delete()


class BulkItemImportPreviewView(ShopContextMixin, APIView):
    """
    Step 1 of Bulk Import: Parse file, validate row-by-row, return error preview.
    Zero DB mutations. PROD-04.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            return Response({"detail": "Only managers and owners can import products."}, status=status.HTTP_403_FORBIDDEN)

        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({"detail": "No file uploaded. Please upload a .xlsx or .csv file."}, status=status.HTTP_400_BAD_REQUEST)

        result = ProductImportParser.parse(file_obj, shop=shop)
        return Response(result, status=status.HTTP_200_OK)


class BulkItemImportCommitView(ShopContextMixin, APIView):
    """
    Step 2 of Bulk Import: Owner explicitly confirms validated rows.
    Atomic batch insert. PROD-04.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            return Response({"detail": "Only shop owners can confirm bulk imports."}, status=status.HTTP_403_FORBIDDEN)

        items_data = request.data.get('items', [])
        if not items_data:
            return Response({"detail": "No items provided for commit."}, status=status.HTTP_400_BAD_REQUEST)

        created_count = 0
        stock_entries_count = 0

        with transaction.atomic():
            for row in items_data:
                name = row.get('name') or row.get('name_en')
                if not name:
                    continue

                item = Item.objects.create(
                    shop=shop,
                    name=name,
                    name_en=row.get('name_en', name),
                    name_hi=row.get('name_hi', ''),
                    category_name=row.get('category_name', 'Others'),
                    brand=row.get('brand', ''),
                    variant_flavor=row.get('variant_flavor', ''),
                    pack_size=row.get('pack_size', ''),
                    unit=row.get('unit', 'pc'),
                    selling_price_paise=row.get('selling_price_paise', 0),
                    cost_price_paise=row.get('cost_price_paise', 0),
                    mrp_paise=row.get('mrp_paise'),
                    barcode=row.get('barcode', ''),
                    hsn_code=row.get('hsn_code', ''),
                    is_active=True,
                )
                created_count += 1

                initial_stock = row.get('initial_stock', 0)
                if initial_stock and initial_stock > 0:
                    StockLedgerEntry.objects.create(
                        shop=shop,
                        item=item,
                        quantity_delta=initial_stock,
                        reason=StockMovementReason.INITIAL_STOCK,
                        unit_cost_paise=row.get('cost_price_paise', 0),
                        notes='Opening stock from bulk import',
                        created_by=request.user
                    )
                    stock_entries_count += 1

        return Response({
            "detail": f"Successfully imported {created_count} products with {stock_entries_count} initial stock entries.",
            "created_count": created_count,
            "stock_entries_count": stock_entries_count,
        }, status=status.HTTP_201_CREATED)


class StockAdjustmentView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = StockAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        item = get_object_or_404(Item, id=data['item'])
        if not self.check_manager_or_owner(item.shop):
            return Response(
                {"detail": "Only managers and owners can adjust stock."},
                status=status.HTTP_403_FORBIDDEN
            )

        variant = None
        if data.get('variant'):
            variant = get_object_or_404(ItemVariant, id=data['variant'], item=item)

        movement = StockService.record_movement(
            shop=item.shop,
            item=item,
            delta=data['quantity_delta'],
            reason=data['reason'],
            variant=variant,
            unit_cost_paise=data.get('unit_cost_paise', 0),
            reference_id=data.get('reference_id', ''),
            notes=data.get('notes', ''),
            user=request.user
        )

        return Response(StockLedgerEntrySerializer(movement).data, status=status.HTTP_201_CREATED)


class StockLedgerView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        if not shop:
            return Response([])

        qs = StockLedgerEntry.objects.filter(shop=shop)
        item_id = request.query_params.get('item_id')
        if item_id:
            qs = qs.filter(item_id=item_id)

        variant_id = request.query_params.get('variant_id')
        if variant_id:
            qs = qs.filter(variant_id=variant_id)

        serializer = StockLedgerEntrySerializer(qs[:100], many=True)
        return Response(serializer.data)


class LowStockAlertView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        if not shop:
            return Response([])
        alerts = InventoryReportService.get_low_stock_items(shop.id)
        return Response(alerts)


class DeadStockReportView(ShopContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        shop = self.get_shop()
        if not shop:
            return Response([])
        days = int(request.query_params.get('days', 30))
        report = InventoryReportService.get_dead_stock_items(shop.id, days=days)
        return Response(report)


class StockAdjustmentViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = StockAdjustmentRequestSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return StockAdjustmentRequest.objects.none()
        return StockAdjustmentRequest.objects.filter(shop=shop).select_related('item', 'variant', 'requested_by', 'reviewed_by')

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = CreateStockAdjustmentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data

        item = get_object_or_404(Item, id=d['item_id'], shop=shop)
        variant = None
        if d.get('variant_id'):
            variant = get_object_or_404(ItemVariant, id=d['variant_id'], item=item)

        is_owner_or_mgr = self.check_manager_or_owner(shop)
        adj = StockAdjustmentService.create_adjustment(
            shop=shop,
            item=item,
            variant=variant,
            quantity_delta=d['quantity_delta'],
            reason=d['reason'],
            notes=d['notes'],
            user=request.user,
            is_owner_or_manager=is_owner_or_mgr
        )
        return Response(StockAdjustmentRequestSerializer(adj).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only shop owners and managers can approve stock adjustments.")
        adj = self.get_object()
        approved = StockAdjustmentService.approve_adjustment(adj, request.user)
        return Response(StockAdjustmentRequestSerializer(approved).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='reject')
    def reject(self, request, pk=None):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only shop owners and managers can reject stock adjustments.")
        adj = self.get_object()
        reason = request.data.get('reason', '')
        rejected = StockAdjustmentService.reject_adjustment(adj, reason, request.user)
        return Response(StockAdjustmentRequestSerializer(rejected).data, status=status.HTTP_200_OK)


class PhysicalStockAuditViewSet(ShopContextMixin, viewsets.ModelViewSet):
    serializer_class = PhysicalStockAuditSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        shop = self.get_shop()
        if not shop:
            return PhysicalStockAudit.objects.none()
        return PhysicalStockAudit.objects.filter(shop=shop).prefetch_related('items__item', 'items__variant').select_related('started_by', 'approved_by')

    def create(self, request, *args, **kwargs):
        shop = self.get_shop()
        serializer = CreatePhysicalStockAuditInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data

        items_counts = []
        for raw_item in d['items']:
            item = get_object_or_404(Item, id=raw_item['item_id'], shop=shop)
            variant = None
            if raw_item.get('variant_id'):
                variant = get_object_or_404(ItemVariant, id=raw_item['variant_id'], item=item)
            items_counts.append({
                'item': item,
                'variant': variant,
                'counted_quantity': int(raw_item['counted_quantity'])
            })

        audit = StockAuditService.create_audit(
            shop=shop,
            user=request.user,
            items_counts=items_counts,
            notes=d.get('notes', '')
        )
        return Response(PhysicalStockAuditSerializer(audit).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='approve')
    def approve(self, request, pk=None):
        shop = self.get_shop()
        if not self.check_manager_or_owner(shop):
            raise exceptions.PermissionDenied("Only shop owners and managers can approve physical stock audits.")
        audit = self.get_object()
        approved = StockAuditService.approve_audit(audit, request.user)
        return Response(PhysicalStockAuditSerializer(approved).data, status=status.HTTP_200_OK)

