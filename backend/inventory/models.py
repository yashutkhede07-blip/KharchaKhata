from django.db import models
from django.conf import settings
from django.utils import timezone
from common.models import ShopScopedModel, UUIDModel, TimeStampedModel, SoftDeleteModel

class ProductCategory(models.TextChoices):
    CIGARETTE = 'Cigarette', 'Cigarette'
    COLD_DRINK = 'Cold Drink', 'Cold Drink'
    CHIPS = 'Chips', 'Chips'
    BISCUIT = 'Biscuit', 'Biscuit'
    MAGGI_SNACKS = 'Maggi and Snacks', 'Maggi and Snacks'
    PREPARED_FOOD = 'Prepared Food', 'Prepared Food'
    CHAI = 'Chai', 'Chai'
    OTHERS = 'Others', 'Others'


class ProductUnit(models.TextChoices):
    PC = 'pc', 'Piece'
    PACK = 'pack', 'Pack'
    KG = 'kg', 'Kilogram'
    LTR = 'ltr', 'Litre'


class Category(ShopScopedModel):
    name = models.CharField(max_length=100)
    display_order = models.PositiveIntegerField(default=0)
    icon = models.CharField(max_length=50, blank=True)

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['display_order', 'name']
        unique_together = ('shop', 'name')

    def __str__(self):
        return f"{self.name} ({self.shop.name})"


class Item(ShopScopedModel):
    category = models.ForeignKey(
        Category,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='items'
    )
    category_name = models.CharField(
        max_length=50,
        choices=ProductCategory.choices,
        default=ProductCategory.OTHERS
    )
    name = models.CharField(max_length=150)
    name_en = models.CharField(max_length=150, blank=True, default='')
    name_hi = models.CharField(max_length=150, blank=True, default='')
    brand = models.CharField(max_length=100, blank=True, default='')
    variant_flavor = models.CharField(max_length=100, blank=True, default='')
    pack_size = models.CharField(max_length=50, blank=True, default='')
    barcode = models.CharField(max_length=64, blank=True, db_index=True)
    selling_price_paise = models.BigIntegerField()
    cost_price_paise = models.BigIntegerField(default=0)
    mrp_paise = models.BigIntegerField(null=True, blank=True)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    hsn_code = models.CharField(max_length=20, blank=True, default='')
    is_active = models.BooleanField(default=True)
    seeded_legacy = models.BooleanField(default=False, db_index=True)
    is_quick_add = models.BooleanField(default=False)
    quick_add_order = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.IntegerField(default=5)
    unit = models.CharField(max_length=20, default=ProductUnit.PC)
    pieces_per_pack = models.PositiveIntegerField(default=1)
    # Cigarette pack/box model (CIG-01)
    sticks_per_pack = models.PositiveIntegerField(default=20)
    packs_per_box = models.PositiveIntegerField(default=10)
    low_stock_threshold_boxes = models.PositiveIntegerField(default=2)

    # --- Cigarette helpers ---
    def sticks_per_box(self):
        return self.sticks_per_pack * self.packs_per_box

    def breakdown_sticks(self, total_sticks):
        spb = self.sticks_per_box()
        boxes = total_sticks // spb
        remainder = total_sticks % spb
        packs = remainder // self.sticks_per_pack
        loose = remainder % self.sticks_per_pack
        return {
            'boxes': boxes,
            'packs': packs,
            'sticks': loose,
            'total_sticks': total_sticks,
            'display': f"{boxes} box, {packs} pack, {loose} stick"
        }

    def is_low_stock_cigarette(self, total_sticks):
        return total_sticks < self.low_stock_threshold_boxes * self.sticks_per_box()

    class Meta:
        ordering = ['name']
        unique_together = ('shop', 'name')
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'barcode'],
                condition=~models.Q(barcode=''),
                name='unique_shop_item_barcode'
            )
        ]

    def __str__(self):
        display_name = self.name_en or self.name
        return f"{display_name} - ₹{self.selling_price_paise / 100:.2f}"

    def save(self, *args, **kwargs):
        if self.name_en and not self.name:
            self.name = self.name_en
        elif self.name and not self.name_en:
            self.name_en = self.name
        super().save(*args, **kwargs)

    def soft_delete(self):
        self.is_active = False
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_active', 'deleted_at'])

    def delete(self, *args, **kwargs):
        self.soft_delete()
        return (1, {self._meta.label: 1})


class ItemVariant(ShopScopedModel):
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name='variants'
    )
    name = models.CharField(max_length=100)
    selling_price_paise = models.BigIntegerField(null=True, blank=True)
    cost_price_paise = models.BigIntegerField(null=True, blank=True)
    mrp_paise = models.BigIntegerField(null=True, blank=True)
    barcode = models.CharField(max_length=64, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']
        unique_together = ('item', 'name')
        constraints = [
            models.UniqueConstraint(
                fields=['shop', 'barcode'],
                condition=~models.Q(barcode=''),
                name='unique_shop_variant_barcode'
            )
        ]

    def __str__(self):
        return f"{self.item.name} - {self.name}"

    def soft_delete(self):
        self.is_active = False
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_active', 'deleted_at'])

    def delete(self, *args, **kwargs):
        self.soft_delete()
        return (1, {self._meta.label: 1})

    @property
    def effective_selling_price_paise(self):
        if self.selling_price_paise is not None:
            return self.selling_price_paise
        return self.item.selling_price_paise

    @property
    def effective_cost_price_paise(self):
        if self.cost_price_paise is not None:
            return self.cost_price_paise
        return self.item.cost_price_paise


class ProductPriceHistory(UUIDModel, TimeStampedModel):
    """
    Tracks every price mutation on products or variants with date, old/new price, and modifying user.
    PROD-05.
    """
    shop = models.ForeignKey(
        'shops.Shop',
        on_delete=models.CASCADE,
        related_name='price_history',
        db_index=True
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name='price_history'
    )
    variant = models.ForeignKey(
        ItemVariant,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='price_history'
    )
    old_price_paise = models.BigIntegerField()
    new_price_paise = models.BigIntegerField()
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='item_price_changes'
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        target = f"{self.item.name} ({self.variant.name})" if self.variant else self.item.name
        return f"{target}: ₹{self.old_price_paise / 100:.2f} -> ₹{self.new_price_paise / 100:.2f}"



class StockMovementReason(models.TextChoices):
    PURCHASE = 'PURCHASE', 'Purchase Received'
    SALE = 'SALE', 'Sale'
    ADJUSTMENT_COUNT = 'ADJUSTMENT_COUNT', 'Inventory Count Adjustment'
    DAMAGE = 'DAMAGE', 'Damaged or Expired'
    THEFT = 'THEFT', 'Missing or Theft'
    RETURN = 'RETURN', 'Customer Return'
    INITIAL_STOCK = 'INITIAL_STOCK', 'Initial Stock Setup'


class StockLedgerEntry(UUIDModel, TimeStampedModel):
    """
    Immutable ledger of all stock quantity changes.
    Direct updates or deletions are strictly prohibited (STCK-03).
    """
    shop = models.ForeignKey(
        'shops.Shop',
        on_delete=models.CASCADE,
        related_name='stock_ledger_entries',
        db_index=True
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name='stock_movements'
    )
    variant = models.ForeignKey(
        ItemVariant,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='stock_movements'
    )
    quantity_delta = models.IntegerField()
    reason = models.CharField(max_length=30, choices=StockMovementReason.choices)
    unit_cost_paise = models.BigIntegerField(default=0)
    reference_id = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='stock_movements_recorded'
    )

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        sign = "+" if self.quantity_delta > 0 else ""
        return f"{self.item.name} {sign}{self.quantity_delta} ({self.reason})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("StockLedgerEntry is immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("StockLedgerEntry is immutable and cannot be deleted.")


class StockAdjustmentStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending Approval'
    APPROVED = 'APPROVED', 'Approved'
    REJECTED = 'REJECTED', 'Rejected'


class StockAdjustmentRequest(ShopScopedModel):
    """
    STCK-06: Adjustments for damage, theft, or count correction.
    Cashiers require owner approval (status=PENDING).
    Owners and managers are auto-approved immediately.
    """
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name='adjustment_requests'
    )
    variant = models.ForeignKey(
        ItemVariant,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='adjustment_requests'
    )
    quantity_delta = models.IntegerField(help_text="Negative for damage/theft reduction, positive for surplus")
    reason = models.CharField(
        max_length=30,
        choices=[
            (StockMovementReason.DAMAGE, 'Damaged or Expired'),
            (StockMovementReason.THEFT, 'Missing or Theft'),
            (StockMovementReason.ADJUSTMENT_COUNT, 'Inventory Count Adjustment'),
        ]
    )
    notes = models.TextField(help_text="Mandatory reason notes")
    status = models.CharField(
        max_length=20,
        choices=StockAdjustmentStatus.choices,
        default=StockAdjustmentStatus.PENDING
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='stock_adjustments_requested'
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='stock_adjustments_reviewed'
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        sign = "+" if self.quantity_delta > 0 else ""
        return f"{self.item.name} {sign}{self.quantity_delta} ({self.reason}) - {self.status}"


class StockAuditStatus(models.TextChoices):
    IN_PROGRESS = 'IN_PROGRESS', 'In Progress'
    SUBMITTED = 'SUBMITTED', 'Submitted for Review'
    APPROVED = 'APPROVED', 'Approved & Reconciled'
    CANCELLED = 'CANCELLED', 'Cancelled'


class PhysicalStockAudit(ShopScopedModel):
    """
    STCK-07: Physical stock take session with discrepancy variance computation.
    """
    status = models.CharField(
        max_length=20,
        choices=StockAuditStatus.choices,
        default=StockAuditStatus.IN_PROGRESS
    )
    notes = models.TextField(blank=True, default='')
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='stock_audits_started'
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='stock_audits_approved'
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Stock Audit {self.id.hex[:8]} - {self.status} ({self.shop.name})"


class PhysicalStockAuditItem(UUIDModel, TimeStampedModel):
    audit = models.ForeignKey(
        PhysicalStockAudit,
        on_delete=models.CASCADE,
        related_name='items'
    )
    item = models.ForeignKey(
        Item,
        on_delete=models.CASCADE,
        related_name='audit_records'
    )
    variant = models.ForeignKey(
        ItemVariant,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='audit_records'
    )
    system_quantity = models.IntegerField()
    counted_quantity = models.IntegerField()
    variance_quantity = models.IntegerField(help_text="counted_quantity - system_quantity")

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"{self.item.name}: sys={self.system_quantity}, counted={self.counted_quantity}, var={self.variance_quantity}"

