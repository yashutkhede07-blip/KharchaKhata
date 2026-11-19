import uuid
from django.db import models
from django.utils import timezone
from django.core.exceptions import ValidationError


class Product(models.Model):
    """
    Product model storing retail items with integer paise monetary values,
    dual English/Hindi naming, shop-scoped barcode uniqueness, and soft delete.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shop_id = models.UUIDField(default=uuid.uuid4, db_index=True)
    name_en = models.CharField(max_length=200)
    name_hi = models.CharField(max_length=200, blank=True)
    category = models.CharField(max_length=100)
    selling_price_paise = models.BigIntegerField(default=0)
    cost_price_paise = models.BigIntegerField(default=0)
    barcode = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name_en']
        constraints = [
            models.UniqueConstraint(
                fields=['shop_id', 'barcode'],
                condition=models.Q(deleted_at__isnull=True) & ~models.Q(barcode=''),
                name='unique_shop_product_barcode'
            )
        ]

    def clean(self):
        super().clean()
        if not isinstance(self.selling_price_paise, int) or self.selling_price_paise < 0:
            raise ValidationError({'selling_price_paise': 'Selling price in paise must be a non-negative integer.'})
        if not isinstance(self.cost_price_paise, int) or self.cost_price_paise < 0:
            raise ValidationError({'cost_price_paise': 'Cost price in paise must be a non-negative integer.'})

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    def soft_delete(self):
        """Soft delete the product instead of hard deleting."""
        self.is_active = False
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_active', 'deleted_at', 'updated_at'])

    def delete(self, using=None, keep_parents=False):
        """Override delete to invoke soft delete."""
        self.soft_delete()

    def __str__(self):
        return f"{self.name_en} ({self.category}) - ₹{self.selling_price_paise / 100:.2f}"
