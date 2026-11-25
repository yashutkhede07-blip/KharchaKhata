from django.db import models
from django.conf import settings
from common.models import UUIDModel, TimeStampedModel


class AuditAction(models.TextChoices):
    CREATE = 'CREATE', 'Create'
    UPDATE = 'UPDATE', 'Update'
    SOFT_DELETE = 'SOFT_DELETE', 'Soft Delete'
    CONFLICT_LOST = 'CONFLICT_LOST', 'Conflict Lost (Overwritten)'
    DISCOUNT_APPLIED = 'DISCOUNT_APPLIED', 'Discount Applied'
    BILL_CANCELLED = 'BILL_CANCELLED', 'Bill Cancelled'
    BILL_REPRINTED = 'BILL_REPRINTED', 'Bill Reprinted'
    BILL_RESENT = 'BILL_RESENT', 'Bill Resent via WhatsApp'
    BILL_HELD = 'BILL_HELD', 'Bill Held'
    BILL_RESUMED = 'BILL_RESUMED', 'Bill Resumed'
    CREDIT_NOTE_ISSUED = 'CREDIT_NOTE_ISSUED', 'Credit Note Issued'
    UDHAAR_LIMIT_OVERRIDDEN = 'UDHAAR_LIMIT_OVERRIDDEN', 'Udhaar Limit Overridden'
    STOCK_ADJUSTMENT_REQUESTED = 'STOCK_ADJUSTMENT_REQUESTED', 'Stock Adjustment Requested'
    STOCK_ADJUSTMENT_APPROVED = 'STOCK_ADJUSTMENT_APPROVED', 'Stock Adjustment Approved'
    STOCK_ADJUSTMENT_REJECTED = 'STOCK_ADJUSTMENT_REJECTED', 'Stock Adjustment Rejected'
    STOCK_AUDIT_APPROVED = 'STOCK_AUDIT_APPROVED', 'Physical Stock Audit Approved'
    SHIFT_HANDOVER = 'SHIFT_HANDOVER', 'Shift Handover Recorded'
    STOCK_CONFLICT = 'STOCK_CONFLICT', 'Stock Conflict Detected'
    PRICE_CHANGED = 'PRICE_CHANGED', 'Price Changed'
    STAFF_LOGIN = 'STAFF_LOGIN', 'Staff Login'
    STAFF_LOGOUT = 'STAFF_LOGOUT', 'Staff Logout'
    DEVICE_REVOKED = 'DEVICE_REVOKED', 'Device Revoked'
    LOGIN_FAILED = 'LOGIN_FAILED', 'Login Failed'
    SHOP_SUSPENDED = 'SHOP_SUSPENDED', 'Shop Suspended'
    SHOP_REACTIVATED = 'SHOP_REACTIVATED', 'Shop Reactivated'


class AuditLogEntry(UUIDModel, TimeStampedModel):
    """
    Immutable audit trail recording every change on critical business entities.
    AUDT-01, AUDT-02, AUDT-03, AUDT-04, AUDT-05.
    """
    shop = models.ForeignKey(
        'shops.Shop',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='audit_logs',
        db_index=True
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='audit_entries'
    )
    model_name = models.CharField(max_length=100, db_index=True)
    record_id = models.CharField(max_length=100, db_index=True)
    action = models.CharField(max_length=50, choices=AuditAction.choices)
    old_values = models.JSONField(default=dict, blank=True)
    new_values = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['shop', 'model_name']),
            models.Index(fields=['shop', 'created_at']),
        ]

    def __str__(self):
        user_str = self.user.phone if self.user else "System"
        return f"[{self.action}] {self.model_name}:{self.record_id} by {user_str}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("AuditLogEntry is immutable and cannot be updated.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("AuditLogEntry is immutable and cannot be deleted.")
