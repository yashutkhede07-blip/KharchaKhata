import logging
from datetime import timedelta
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from accounts.authentication import generate_tokens_for_user
from accounts.models import ActiveSession, DeviceSession, User
from accounts.serializers import mask_ip, mask_phone
from audit.models import AuditAction, AuditLogEntry
from shops.models import Shop, ShopMember

logger = logging.getLogger(__name__)


def get_otp_lockout_seconds() -> int:
    return getattr(settings, 'OTP_LOCKOUT_SECONDS', 900)


def get_otp_max_attempts() -> int:
    return getattr(settings, 'OTP_MAX_VERIFY_ATTEMPTS', 3)


def lockout_cache_key(phone: str) -> str:
    return f"otp_lockout_{phone}"


def set_phone_lockout(phone: str) -> None:
    seconds = get_otp_lockout_seconds()
    locked_until = (timezone.now() + timedelta(seconds=seconds)).timestamp()
    cache.set(lockout_cache_key(phone), locked_until, timeout=seconds + 60)


def is_phone_locked_out(phone: str) -> bool:
    locked_until = cache.get(lockout_cache_key(phone))
    if not locked_until:
        return False
    if isinstance(locked_until, (int, float)):
        if timezone.now().timestamp() < locked_until:
            return True
        cache.delete(lockout_cache_key(phone))
        return False
    return bool(locked_until)


def record_auth_audit(
    *,
    action: str,
    model_name: str,
    record_id: str,
    notes: str,
    user=None,
    shop=None,
    new_values: dict | None = None,
) -> None:
    """Best-effort immutable auth audit logging with structured error logging."""
    try:
        AuditLogEntry.objects.create(
            shop=shop,
            user=user,
            model_name=model_name,
            record_id=record_id,
            action=action,
            new_values=new_values or {},
            notes=notes,
        )
    except Exception:
        logger.warning("Failed to write auth audit log action=%s record_id=%s", action, record_id, exc_info=True)


def get_user_primary_shop(user: User):
    owned = Shop.objects.filter(owner=user).first()
    if owned:
        return owned
    member = ShopMember.objects.filter(user=user).select_related('shop').first()
    return member.shop if member else None


def check_device_limit_and_issue_tokens(
    *,
    user: User,
    user_shop,
    device_id: str,
    device_name: str,
    ip: str,
    user_agent: str,
) -> tuple[dict | None, str | None]:
    """
    Enforce per-login active device limit and issue hashed DeviceSession + JWT tokens.
    Returns (tokens_dict, error_message).
    """
    active_cutoff = timezone.now() - timedelta(days=30)
    active_sessions = DeviceSession.objects.filter(
        user=user,
        revoked_at__isnull=True,
        last_seen_at__gte=active_cutoff,
    )
    active_device_ids = set(active_sessions.values_list('device_id', flat=True))

    max_devices = 2
    if user_shop and hasattr(user_shop, 'subscription') and user_shop.subscription.plan:
        max_devices = user_shop.subscription.plan.max_devices_per_login

    if device_id not in active_device_ids and len(active_device_ids) >= max_devices:
        record_auth_audit(
            shop=user_shop,
            user=user,
            model_name='User',
            record_id=str(user.id),
            action=AuditAction.LOGIN_FAILED,
            notes=f"Device limit exceeded ({len(active_device_ids)}/{max_devices}) for device {device_id[:8]}",
        )
        return None, f"This account is already active on {max_devices} devices. Log out from one device to continue."

    tokens = generate_tokens_for_user(user, device_id=device_id, device_name=device_name)

    DeviceSession.objects.update_or_create(
        user=user,
        device_id=device_id,
        defaults={
            'shop': user_shop,
            'user_agent': user_agent[:512] if user_agent else '',
            'ip_address': ip,
            'session_token_hash': tokens['access_hash'],
            'refresh_token_hash': tokens['refresh_hash'],
            'last_seen_at': timezone.now(),
            'revoked_at': None,
        },
    )

    ActiveSession.objects.update_or_create(
        user=user,
        device_id=device_id,
        defaults={
            'device_name': device_name,
            'jti': tokens['access_jti'],
            'ip_address': ip,
        },
    )

    record_auth_audit(
        shop=user_shop,
        user=user,
        model_name='User',
        record_id=str(user.id),
        action=AuditAction.STAFF_LOGIN,
        new_values={'device_id': device_id, 'ip': mask_ip(ip)},
        notes='Staff logged in via OTP',
    )
    return tokens, None
