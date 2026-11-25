# Plan 15-01 Summary: Tenant Isolation, Shop-Scoped Logins & Platform Admin 2FA

## Objective
Enforce strict tenant isolation where non-admin logins belong to exactly one shop, prevent cross-tenant access across querysets and DRF views, and harden platform admin operations with IP allowlisting, 2FA (password + OTP), and audit logging.

## Changes Delivered
- **`backend/common/mixins.py`**:
  - Implemented `ShopContextMixin`: Enforces tenant boundary for all authenticated viewsets. Non-superuser accounts attempting to query or pass a `shop_id` outside their shop are blocked with `403 PermissionDenied("You do not have access to this shop's data.")`.
  - Added write-guard inside `ShopContextMixin.initial()` to block mutating operations if the shop's subscription is expired/read-only.
- **`backend/accounts/views.py`**:
  - `PlatformAdminLoginView`: Enforces platform admin IP allowlisting (`ADMIN_ALLOWED_IPS`), requires password verification + OTP 2FA for superusers.
  - `PlatformAdminShopViewSet`: Platform-level shop administration for superusers: list shops, view subscription statuses, extend trials, suspend shop (`/api/auth/platform/shops/{id}/suspend/` with mandatory audit reason), and reactivate shop.
- **`backend/audit/models.py` & `backend/audit/views.py`**:
  - Added `SHOP_SUSPENDED` and `SHOP_REACTIVATED` to `AuditAction`.
  - Made `shop` nullable on `AuditLogEntry` for platform-level audit logging.
  - Migration `audit.0006_alter_auditlogentry_action_alter_auditlogentry_shop.py`.
