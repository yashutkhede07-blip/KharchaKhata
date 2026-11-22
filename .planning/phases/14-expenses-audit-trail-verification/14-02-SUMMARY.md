# Plan 14-02 Summary: Universal Immutable Audit Trail Coverage

## Objective
Guarantee comprehensive immutable audit log coverage (`AUDT-05`) across discounts, price changes, returns, cancels, stock adjustments, and staff logins. Ensure all audit entries cannot be edited or deleted.

## Changes Delivered
- **`backend/audit/models.py`**: Added `PRICE_CHANGED` and `STAFF_LOGIN` to `AuditAction`.
- **Migration**: Applied non-destructive migration `audit.0005_alter_auditlogentry_action`.
- **`backend/accounts/views.py`**: In `VerifyOTPView`, hooked successful OTP verification to create `AuditAction.STAFF_LOGIN` entries for user shops.
- **`backend/inventory/views.py`**: In `ItemViewSet.perform_update` and `ItemVariantViewSet.perform_update`, hooked price changes to create `AuditAction.PRICE_CHANGED` entries with old and new prices.
- **Audit Immutability**: Verified `AuditLogEntry` prevents edit/delete by raising `ValueError` in `save(update)` and `delete()`.
