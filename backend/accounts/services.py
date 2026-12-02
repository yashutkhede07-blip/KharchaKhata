import logging
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.utils import timezone

from accounts.authentication import generate_tokens_for_user
from accounts.models import ActiveSession, DeviceSession, OTP, User
from accounts.serializers import mask_ip, mask_phone
from audit.models import AuditAction, AuditLogEntry
from shops.models import Role, Shop, ShopMember

logger = logging.getLogger(__name__)


def get_otp_lockout_seconds() -> int:
    return getattr(settings, 'OTP_LOCKOUT_SECONDS', 900)


def get_otp_max_attempts() -> int:
    return getattr(settings, 'OTP_MAX_VERIFY_ATTEMPTS', 3)


def lockout_cache_key(identifier: str) -> str:
    return f"otp_lockout_{identifier.strip().lower()}"


def _is_key_locked_out(key: str) -> bool:
    locked_until = cache.get(key)
    if not locked_until:
        return False
    if isinstance(locked_until, (int, float)):
        if timezone.now().timestamp() < locked_until:
            return True
        cache.delete(key)
        return False
    return bool(locked_until)


def is_phone_locked_out(phone: str) -> bool:
    return bool(phone and _is_key_locked_out(lockout_cache_key(phone)))


def is_otp_locked_out(*, phone: str = '', email: str = '') -> bool:
    if phone and _is_key_locked_out(lockout_cache_key(phone)):
        return True
    if email and _is_key_locked_out(lockout_cache_key(email)):
        return True
    return False


def set_phone_lockout(phone: str) -> None:
    if not phone:
        return
    seconds = get_otp_lockout_seconds()
    locked_until = (timezone.now() + timedelta(seconds=seconds)).timestamp()
    cache.set(lockout_cache_key(phone), locked_until, timeout=seconds + 60)


def set_otp_lockout(*, phone: str = '', email: str = '') -> None:
    if phone:
        set_phone_lockout(phone)
    if email:
        set_phone_lockout(email.strip().lower())


def mask_email(email: str) -> str:
    if not email or '@' not in email:
        return ''
    local, domain = email.split('@', 1)
    if len(local) <= 2:
        masked_local = local[0] + '***'
    else:
        masked_local = local[:2] + '***' + local[-1]
    return f"{masked_local}@{domain}"


def create_and_hash_otp(*, phone: str, email: str = '', ttl_minutes: int = 5) -> tuple[OTP, str]:
    """Generate a 6-digit OTP and store only its salted password hash."""
    raw_code = f"{secrets.randbelow(900000) + 100000:06d}"
    expires_at = timezone.now() + timedelta(minutes=ttl_minutes)
    otp_obj = OTP.objects.create(
        phone=phone,
        email=email.strip().lower() if email else '',
        code='',
        code_hash=make_password(raw_code),
        expires_at=expires_at,
    )
    return otp_obj, raw_code


def parse_device_name(device_name: str, user_agent: str, device_id: str) -> str:
    if device_name and device_name.strip():
        return device_name.strip()[:128]
    ua = (user_agent or '').strip()
    if not ua:
        return f"Device {device_id[:8]}"
    browser = 'Browser'
    if 'Edg' in ua:
        browser = 'Edge'
    elif 'Chrome' in ua:
        browser = 'Chrome'
    elif 'Firefox' in ua:
        browser = 'Firefox'
    elif 'Safari' in ua:
        browser = 'Safari'

    platform_name = ''
    if 'Android' in ua:
        platform_name = 'Android'
    elif 'iPhone' in ua or 'iPad' in ua:
        platform_name = 'iOS'
    elif 'Windows' in ua:
        platform_name = 'Windows'
    elif 'Mac' in ua:
        platform_name = 'Mac'
    elif 'Linux' in ua:
        platform_name = 'Linux'

    return f"{browser} on {platform_name}" if platform_name else ua[:48]


def serialize_conflict_devices(active_sessions) -> list[dict]:
    devices = []
    for session in active_sessions:
        devices.append({
            'id': str(session.id),
            'device_id': session.device_id,
            'device_name': parse_device_name(session.device_name, session.user_agent, session.device_id),
            'user_agent': session.user_agent,
            'last_seen_at': session.last_seen_at.isoformat(),
            'masked_ip': mask_ip(session.ip_address),
            'ip_address': mask_ip(session.ip_address),
        })
    return devices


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


def get_user_role_for_shop(user: User, user_shop) -> str:
    if user_shop and user_shop.owner != user:
        member = ShopMember.objects.filter(shop=user_shop, user=user).first()
        return member.role if member else Role.OWNER
    return 'owner'


def check_device_limit_and_issue_tokens(
    *,
    user: User,
    user_shop,
    device_id: str,
    device_name: str,
    ip: str,
    user_agent: str,
) -> tuple[dict | None, dict | None]:
    """
    Enforce per-login active device limit and issue hashed DeviceSession + JWT tokens.
    Returns (tokens_dict, conflict_info_dict).
    """
    active_cutoff = timezone.now() - timedelta(days=30)
    active_sessions = list(
        DeviceSession.objects.filter(
            user=user,
            revoked_at__isnull=True,
            last_seen_at__gte=active_cutoff,
        ).order_by('-last_seen_at')
    )
    active_device_ids = {s.device_id for s in active_sessions}

    max_devices = 2
    if user_shop and hasattr(user_shop, 'subscription') and user_shop.subscription.plan:
        max_devices = user_shop.subscription.plan.max_devices_per_login

    resolved_name = parse_device_name(device_name, user_agent, device_id)

    if device_id not in active_device_ids and len(active_device_ids) >= max_devices:
        record_auth_audit(
            shop=user_shop,
            user=user,
            model_name='User',
            record_id=str(user.id),
            action=AuditAction.LOGIN_FAILED,
            notes=f"Device limit exceeded ({len(active_device_ids)}/{max_devices}) for device {device_id[:8]}",
        )
        return None, {
            'error': f"This account is active on {max_devices} devices. Log out from one to continue.",
            'active_devices': serialize_conflict_devices(active_sessions),
        }

    tokens = generate_tokens_for_user(user, device_id=device_id, device_name=resolved_name)

    DeviceSession.objects.update_or_create(
        user=user,
        device_id=device_id,
        defaults={
            'shop': user_shop,
            'device_name': resolved_name,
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
            'device_name': resolved_name,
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
