# Plan 15-04 Summary: Security Hardening & Rate Limiting

## Objective
Enforce rate limiting on login/OTP endpoints, 5-minute expiry with 3-attempt lockout per phone, E.164 phone masking, hashed token storage, and immutable audit logging.

## Changes Delivered
- **`backend/accounts/views.py`**:
  - `SendOTPView` and `VerifyOTPView`: Enforced 5-minute expiry, max 3 verification attempts per OTP, and 15-minute lockout per phone upon 3 failures.
  - Rate limiting added on OTP endpoints per phone and per IP using Django cache.
  - Phones masked in responses and logs (`******` + last 4 digits).
  - Stored SHA-256 hashes of session tokens and refresh tokens in `DeviceSession`.
- **`backend/audit/models.py`**:
  - Added audit actions: `LOGIN_FAILED`, `STAFF_LOGIN`, `STAFF_LOGOUT`, `DEVICE_REVOKED`.
  - Immutable audit trail: audit records cannot be edited or deleted.
