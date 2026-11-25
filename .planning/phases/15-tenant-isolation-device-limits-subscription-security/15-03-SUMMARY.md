# Plan 15-03 Summary: Subscription-Based Access & Plan Limits

## Objective
Implement full plan lifecycle states (`TRIAL`, `ACTIVE`, `GRACE`, `EXPIRED`, `SUSPENDED`), server-side 403 write blocking for expired shops, login rejection for suspended shops, editable plan limits, and idempotent webhook handling.

## Changes Delivered
- **`backend/subscriptions/models.py`**:
  - Added `SUSPENDED = 'SUSPENDED', 'Suspended'` to `SubscriptionStatus`.
  - Added explicit, admin-editable fields to `Plan`: `max_employee_logins`, `max_devices_per_login`, `backup_retention_days`, and `export_access`.
  - Added `is_login_allowed()` (False for `SUSPENDED`) and updated `is_write_allowed()` (False for `EXPIRED` beyond grace and `SUSPENDED`).
  - Migration `subscriptions.0002_plan_backup_retention_days_plan_export_access_and_more.py`.
- **`backend/common/mixins.py` & `backend/subscriptions/permissions.py`**:
  - Enforced `is_write_allowed()` on mutating HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`) across all domain viewsets. Expired shops can log in, view records, and export reports, but writes are rejected with `403 PermissionDenied`.
- **`backend/accounts/views.py`**:
  - `VerifyOTPView`: Checks if user's shop is `SUSPENDED`. Suspended shop logins are rejected with `403` (`"Shop subscription is suspended. Contact support."`).
