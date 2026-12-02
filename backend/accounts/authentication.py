import jwt
import uuid
import hashlib
from datetime import datetime, timedelta, timezone as dt_timezone
from django.conf import settings
from django.utils import timezone
from rest_framework import authentication, exceptions
from accounts.models import User, TokenBlocklist, DeviceSession

JWT_SECRET = getattr(settings, 'SECRET_KEY', 'jwt-fallback-key')
JWT_ALGORITHM = 'HS256'


def hash_token(token: str) -> str:
    """SHA-256 hash for secure token storage."""
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


def generate_tokens_for_user(user: User, device_id: str = '', device_name: str = '') -> dict:
    """
    SEC-02: Generates a short-lived 15-minute access token and a 30-day rotating refresh token.
    Tokens are stored hashed in DeviceSession.
    """
    now = datetime.now(dt_timezone.utc)
    access_jti = str(uuid.uuid4())
    refresh_jti = str(uuid.uuid4())

    access_payload = {
        'token_type': 'access',
        'jti': access_jti,
        'user_id': str(user.id),
        'phone': user.phone,
        'device_id': device_id,
        'exp': int((now + timedelta(minutes=15)).timestamp()),  # 15 minutes
        'iat': int(now.timestamp())
    }

    refresh_payload = {
        'token_type': 'refresh',
        'jti': refresh_jti,
        'user_id': str(user.id),
        'device_id': device_id,
        'exp': int((now + timedelta(days=30)).timestamp()),     # 30 days
        'iat': int(now.timestamp())
    }

    access_token = jwt.encode(access_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
    refresh_token = jwt.encode(refresh_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

    return {
        'access': access_token,
        'refresh': refresh_token,
        'access_expires_in': 900,  # 15 minutes (900s)
        'refresh_expires_in': 86400 * 30,
        'access_jti': access_jti,
        'refresh_jti': refresh_jti,
        'access_hash': hash_token(access_token),
        'refresh_hash': hash_token(refresh_token)
    }


def generate_conflict_token(user: User, device_id: str, device_name: str = '', user_agent: str = '') -> str:
    """Short-lived token allowing a user who passed OTP verification to resolve a 2-device limit."""
    now = datetime.now(dt_timezone.utc)
    payload = {
        'token_type': 'device_conflict',
        'jti': str(uuid.uuid4()),
        'user_id': str(user.id),
        'device_id': device_id,
        'device_name': device_name,
        'user_agent': user_agent[:256] if user_agent else '',
        'exp': int((now + timedelta(minutes=5)).timestamp()),
        'iat': int(now.timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise exceptions.AuthenticationFailed('Token has expired.')
    except jwt.InvalidTokenError:
        raise exceptions.AuthenticationFailed('Invalid token.')


class JWTAuthentication(authentication.BaseAuthentication):
    """
    DRF authentication class validating JWTs against signature, expiration,
    database token blocklist, and unrevoked DeviceSession status.
    """
    def authenticate_header(self, request):
        return 'Bearer'

    def authenticate(self, request):
        auth_header = request.headers.get('Authorization')
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            return None

        raw_token = parts[1]
        payload = decode_token(raw_token)

        if payload.get('token_type') != 'access':
            raise exceptions.AuthenticationFailed('Invalid token type.')

        jti = payload.get('jti')
        if jti and TokenBlocklist.objects.filter(jti=jti).exists():
            raise exceptions.AuthenticationFailed('Token has been revoked.')

        user_id = payload.get('user_id')
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            raise exceptions.AuthenticationFailed('User not found.')

        if not user.is_active or user.is_deleted:
            raise exceptions.AuthenticationFailed('User account is disabled.')

        device_id = payload.get('device_id')
        device_session = None
        if device_id:
            # Check DeviceSession active state
            device_session = DeviceSession.objects.filter(
                user=user,
                device_id=device_id
            ).order_by('-last_seen_at').first()

            if device_session:
                if device_session.revoked_at is not None:
                    raise exceptions.AuthenticationFailed('Session has been revoked.')
                # 30-day inactivity check
                if (timezone.now() - device_session.last_seen_at).days >= 30:
                    device_session.revoked_at = timezone.now()
                    device_session.save(update_fields=['revoked_at'])
                    raise exceptions.AuthenticationFailed('Session expired due to 30 days of inactivity.')

                # Update last_seen_at
                device_session.last_seen_at = timezone.now()
                device_session.save(update_fields=['last_seen_at'])

        request.auth_jti = jti
        request.device_id = device_id
        request.device_session = device_session
        return (user, raw_token)

