# Phase 15 Research: Tenant Isolation, Device Limits & Subscription Security

## Scope & Constraints
- Change ONLY `accounts`, `sessions` (DeviceSession), and `subscriptions` modules.
- Keep sync engine, billing, and design tokens unchanged.
- Non-destructive migrations for every model change; never drop a column.
- Strict delivery order:
  1. Tenant isolation and logins
  2. Device limit (max 2 active devices per login)
  3. Subscription-based access
  4. Security
  5. Tests (mandatory)

## Design Decisions
1. **Tenant Isolation**:
   - Every non-platform-admin login belongs to exactly one shop.
   - Platform admin: superuser/staff not tied to any shop; admin routes require IP allowlist check (`ADMIN_ALLOWED_IPS` from env) and 2FA (password + OTP). Admin actions require mandatory reason audit-logged.
   - Strict query filtering: if not superuser, queryset filters `shop=user_shop`. If cross-tenant access is attempted, return 403 or 404.
2. **Device Limit**:
   - `DeviceSession` model: `device_id`, `user`, `shop`, `user_agent`, `ip_address`, `session_token_hash`, `refresh_token_hash`, `created_at`, `last_seen_at`, `revoked_at`.
   - Max 2 active devices per login (unrevoked and active within 30 days).
   - 3rd device blocked with exact message: `"This account is already active on 2 devices. Log out from one device to continue."`
   - Owner can revoke devices from settings; revoking frees slot immediately.
   - 15-minute access token expiry, rotating refresh tokens (30 days).
   - Refresh token reuse revokes all sessions for that login.
   - Tokens stored hashed with SHA-256 (`hashlib.sha256`).
3. **Subscription-Based Access**:
   - States: `TRIAL` (14 days), `ACTIVE`, `GRACE` (5 days), `EXPIRED` (read-only), `SUSPENDED` (platform admin).
   - Suspended: login blocked entirely (status 403).
   - Expired: login allowed, read allowed, mutating writes return 403 server-side.
   - Plan model: add `max_employee_logins`, `max_devices_per_login`, `backup_retention_days`, `export_access` editable from admin.
   - Webhooks: signature verified, raw saved in `SubscriptionEvent`, processed idempotently in django-q2 job.
4. **Security**:
   - OTP: 5-min expiry, max 3 attempts, 15-min lockout per phone.
   - Rate limiting on login and OTP per phone & IP via database cache.
   - Phone numbers stored in E.164, masked in logs and device list (`******1234`).
   - Audit trail for all logins, logouts, revokes, and failed attempts.
