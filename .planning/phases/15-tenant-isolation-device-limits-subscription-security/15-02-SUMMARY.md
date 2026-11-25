# Plan 15-02 Summary: Device Limit & DeviceSession Management

## Objective
Enforce the 2-device limit per login, track device sessions in a `DeviceSession` database model, provide remote revocation from Settings, rotate refresh tokens, and guard offline sync push/pull against revoked sessions.

## Changes Delivered
- **`backend/accounts/models.py`**:
  - Created `DeviceSession` model tracking `device_id`, `user`, `shop`, `user_agent`, `ip_address`, `session_token_hash`, `refresh_token_hash`, `created_at`, `last_seen_at`, and `revoked_at`.
  - Non-destructive migration `accounts.0002_devicesession.py`.
- **`backend/accounts/views.py`**:
  - `VerifyOTPView`: Rejects 3rd device login with `403` and exact message `"This account is already active on 2 devices. Log out from one device to continue."`
  - `RefreshTokenView`: Rotates refresh tokens on each refresh. Reusing an old refresh token revokes all sessions for that login immediately.
  - `LogoutView`: Marks `DeviceSession.revoked_at = timezone.now()`, instantly freeing the device slot.
  - `DeviceSessionViewSet`: Allows owner and platform admin to view active sessions with masked phone numbers (`******1234`), masked IPs, and `last_seen_at`. Provides `POST /api/auth/devices/{id}/revoke/` to revoke any active device.
- **`backend/sync/views.py`**:
  - `SyncPushView` and `SyncPullView` validate the requesting device session. If revoked, writes are rejected with `403` (`{'error': 'Device session has been revoked. Writes rejected.', 'revoked': True}`) without dropping outbox items.
