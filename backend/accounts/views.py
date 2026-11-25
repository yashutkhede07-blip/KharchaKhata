import os
import uuid
import secrets
from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from django.core.cache import cache
from django_ratelimit.core import is_ratelimited
from rest_framework.views import APIView
from rest_framework import viewsets
from rest_framework.response import Response
from rest_framework import status, permissions, exceptions
from rest_framework.decorators import action

from accounts.models import User, OTP, TokenBlocklist, ActiveSession, DeviceSession
from accounts.serializers import (
    SendOTPSerializer, VerifyOTPSerializer, UserSerializer, ActiveSessionSerializer,
    DeviceSessionSerializer, RefreshTokenInputSerializer, PlatformAdminLoginSerializer,
    mask_phone, mask_ip
)
from accounts.sms import get_sms_backend
from accounts.authentication import generate_tokens_for_user, decode_token, hash_token
from common.middleware import get_client_ip, is_ip_allowed
from shops.models import Shop, ShopMember, Role
from subscriptions.models import SubscriptionStatus, Plan
from audit.models import AuditLogEntry, AuditAction

OTP_LOCKOUT_SECONDS = 900          # 15-minute lockout after 3 bad attempts
OTP_MAX_VERIFY_ATTEMPTS = 3        # PHON-07: max 3 attempts before lockout


def _lockout_cache_key(phone: str) -> str:
    return f"otp_lockout_{phone}"


def _set_lockout(phone: str) -> None:
    locked_until = (timezone.now() + timedelta(seconds=OTP_LOCKOUT_SECONDS)).timestamp()
    cache.set(_lockout_cache_key(phone), locked_until, timeout=OTP_LOCKOUT_SECONDS + 60)


def _is_locked_out(phone: str) -> bool:
    locked_until = cache.get(_lockout_cache_key(phone))
    if not locked_until:
        return False
    if isinstance(locked_until, (int, float)):
        if timezone.now().timestamp() < locked_until:
            return True
        cache.delete(_lockout_cache_key(phone))
        return False
    return bool(locked_until)


class SendOTPView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = SendOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data['phone']   # already E.164 (+91XXXXXXXXXX)

        # SEC-04: reject while phone is in lockout
        if _is_locked_out(phone):
            return Response(
                {'error': 'Maximum attempts exceeded. Account locked for 15 minutes.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        # Rate limit per phone (3/10m) & per IP (10/10m) via django-ratelimit
        raw_req = getattr(request, '_request', request)
        if is_ratelimited(raw_req, group='otp_send_phone', key=lambda g, r: phone, rate='3/10m', method='POST', increment=True):
            return Response(
                {'error': 'Too many OTP requests for this phone. Please wait 10 minutes.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        if is_ratelimited(raw_req, group='otp_send_ip', key='ip', rate='10/10m', method='POST', increment=True):
            return Response(
                {'error': 'Too many OTP requests from this network. Please wait 10 minutes.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        # Generate 6-digit numeric OTP; 5-minute expiry
        code = f"{secrets.randbelow(900000) + 100000:06d}"
        expires_at = timezone.now() + timedelta(minutes=5)

        OTP.objects.create(
            phone=phone,
            code=code,
            expires_at=expires_at
        )

        sms_backend = get_sms_backend()
        sms_backend.send_otp(phone, code)

        return Response({
            'message': 'OTP sent successfully.',
            'phone': phone,
            'expires_in_seconds': 300
        }, status=status.HTTP_200_OK)


class VerifyOTPView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = VerifyOTPSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data['phone']   # E.164
        code = serializer.validated_data['code']
        device_id = request.headers.get('X-Device-ID') or serializer.validated_data.get('device_id') or str(uuid.uuid4())
        device_name = serializer.validated_data.get('device_name', '')
        ip = request.META.get('REMOTE_ADDR', '127.0.0.1')
        user_agent = request.META.get('HTTP_USER_AGENT', '')

        # Rate limit verification attempts by IP via django-ratelimit
        raw_req = getattr(request, '_request', request)
        if is_ratelimited(raw_req, group='otp_verify_ip', key='ip', rate='25/10m', method='POST', increment=True):
            return Response(
                {'error': 'Too many verification attempts from this network. Please wait 10 minutes.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        # Reject while phone is in lockout
        if _is_locked_out(phone):
            return Response(
                {'error': 'Maximum attempts exceeded. Account locked for 15 minutes.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        otp_record = OTP.objects.filter(phone=phone, is_verified=False).order_by('-created_at').first()

        if not otp_record or otp_record.is_expired:
            return Response({'error': 'OTP has expired or is invalid.'}, status=status.HTTP_400_BAD_REQUEST)

        if otp_record.is_locked:
            _set_lockout(phone)
            return Response(
                {'error': 'Maximum attempts exceeded. Account locked for 15 minutes.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS
            )

        if otp_record.code != code:
            otp_record.attempts_count += 1
            otp_record.save(update_fields=['attempts_count'])
            remaining = max(0, OTP_MAX_VERIFY_ATTEMPTS - otp_record.attempts_count)

            if otp_record.attempts_count >= OTP_MAX_VERIFY_ATTEMPTS:
                _set_lockout(phone)
                # Audit log failed attempt
                try:
                    u = User.objects.filter(phone=phone).first()
                    s = Shop.objects.filter(owner=u).first() if u else None
                    AuditLogEntry.objects.create(
                        shop=s,
                        user=u,
                        model_name='User',
                        record_id=str(u.id) if u else phone,
                        action=AuditAction.LOGIN_FAILED,
                        notes=f"OTP verification locked out for {mask_phone(phone)}"
                    )
                except Exception:
                    pass

                return Response(
                    {'error': 'Maximum attempts exceeded. Account locked for 15 minutes.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                )

            return Response({
                'error': 'Incorrect OTP.',
                'remaining_attempts': remaining
            }, status=status.HTTP_400_BAD_REQUEST)

        # Success - mark verified
        otp_record.is_verified = True
        otp_record.save(update_fields=['is_verified'])

        user, _ = User.objects.get_or_create(phone=phone)

        # Tenant & Subscription Access Check (SEC-01, SEC-03)
        user_shop = Shop.objects.filter(owner=user).first() or getattr(
            ShopMember.objects.filter(user=user).select_related('shop').first(), 'shop', None
        )

        if not user.is_superuser and user_shop:
            sub = getattr(user_shop, 'subscription', None)
            if sub and not sub.is_login_allowed():
                # Suspended shops cannot log in (SEC-03)
                try:
                    AuditLogEntry.objects.create(
                        shop=user_shop,
                        user=user,
                        model_name='User',
                        record_id=str(user.id),
                        action=AuditAction.LOGIN_FAILED,
                        notes='Blocked login: shop is suspended by platform admin'
                    )
                except Exception:
                    pass
                return Response(
                    {'error': 'This shop has been suspended by the platform administrator.'},
                    status=status.HTTP_403_FORBIDDEN
                )

        # Device limit check: max 2 active devices per login (SEC-02)
        active_cutoff = timezone.now() - timedelta(days=30)
        active_sessions = DeviceSession.objects.filter(
            user=user,
            revoked_at__isnull=True,
            last_seen_at__gte=active_cutoff
        )
        active_device_ids = set(active_sessions.values_list('device_id', flat=True))

        max_devices = 2
        if user_shop and getattr(user_shop, 'subscription', None) and user_shop.subscription.plan:
            max_devices = user_shop.subscription.plan.max_devices_per_login

        if device_id not in active_device_ids and len(active_device_ids) >= max_devices:
            try:
                AuditLogEntry.objects.create(
                    shop=user_shop,
                    user=user,
                    model_name='User',
                    record_id=str(user.id),
                    action=AuditAction.LOGIN_FAILED,
                    notes=f"Device limit exceeded ({len(active_device_ids)}/{max_devices}) for device {device_id[:8]}"
                )
            except Exception:
                pass
            return Response(
                {'error': f"This account is already active on {max_devices} devices. Log out from one device to continue."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Issue JWT tokens (15-min access, 30-day rotating refresh)
        tokens = generate_tokens_for_user(user, device_id=device_id, device_name=device_name)

        # Update or create DeviceSession with hashed tokens
        device_session, _ = DeviceSession.objects.update_or_create(
            user=user,
            device_id=device_id,
            defaults={
                'shop': user_shop,
                'user_agent': user_agent,
                'ip_address': ip,
                'session_token_hash': tokens['access_hash'],
                'refresh_token_hash': tokens['refresh_hash'],
                'last_seen_at': timezone.now(),
                'revoked_at': None
            }
        )

        # Legacy ActiveSession record for backwards-compatibility
        ActiveSession.objects.update_or_create(
            user=user,
            device_id=device_id,
            defaults={
                'device_name': device_name,
                'jti': tokens['access_jti'],
                'ip_address': ip
            }
        )

        # Audit log staff login
        try:
            AuditLogEntry.objects.create(
                shop=user_shop,
                user=user,
                model_name='User',
                record_id=str(user.id),
                action=AuditAction.STAFF_LOGIN,
                new_values={'device_id': device_id, 'ip': mask_ip(ip)},
                notes='Staff logged in via OTP'
            )
        except Exception:
            pass

        return Response({
            'tokens': tokens,
            'user': UserSerializer(user).data,
            'shop_id': str(user_shop.id) if user_shop else None,
        }, status=status.HTTP_200_OK)


class RefreshTokenView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RefreshTokenInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw_refresh = serializer.validated_data['refresh']

        try:
            payload = decode_token(raw_refresh)
        except Exception as e:
            raise exceptions.AuthenticationFailed(str(e))

        if payload.get('token_type') != 'refresh':
            raise exceptions.AuthenticationFailed('Invalid token type.')

        user_id = payload.get('user_id')
        device_id = payload.get('device_id')
        jti = payload.get('jti')

        user = User.objects.filter(id=user_id, is_active=True).first()
        if not user:
            raise exceptions.AuthenticationFailed('User not found.')

        incoming_hash = hash_token(raw_refresh)

        # Check TokenBlocklist
        if jti and TokenBlocklist.objects.filter(jti=jti).exists():
            # Refresh token reuse detected! Revoke all sessions for that login
            DeviceSession.objects.filter(user=user).update(revoked_at=timezone.now())
            raise exceptions.AuthenticationFailed('Refresh token reuse detected. All sessions revoked for security.')

        device_session = DeviceSession.objects.filter(user=user, device_id=device_id).first()
        if not device_session or device_session.revoked_at is not None:
            raise exceptions.AuthenticationFailed('Session has been revoked.')

        if device_session.refresh_token_hash and device_session.refresh_token_hash != incoming_hash:
            # Token reuse detected! Revoke all sessions
            DeviceSession.objects.filter(user=user).update(revoked_at=timezone.now())
            TokenBlocklist.objects.create(jti=jti, user=user, expires_at=timezone.now() + timedelta(days=30))
            raise exceptions.AuthenticationFailed('Refresh token reuse detected. All sessions revoked for security.')

        # Invalidate old refresh token jti
        TokenBlocklist.objects.get_or_create(
            jti=jti,
            user=user,
            defaults={'expires_at': timezone.now() + timedelta(days=30)}
        )

        # Generate rotated tokens
        new_tokens = generate_tokens_for_user(user, device_id=device_id)

        # Update DeviceSession hashes & last_seen_at
        device_session.session_token_hash = new_tokens['access_hash']
        device_session.refresh_token_hash = new_tokens['refresh_hash']
        device_session.last_seen_at = timezone.now()
        device_session.save(update_fields=['session_token_hash', 'refresh_token_hash', 'last_seen_at'])

        return Response(new_tokens, status=status.HTTP_200_OK)


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        user = request.user
        device_id = getattr(request, 'device_id', None) or request.data.get('device_id')
        jti = getattr(request, 'auth_jti', None)

        if jti:
            TokenBlocklist.objects.get_or_create(
                jti=jti,
                user=user,
                defaults={'expires_at': timezone.now() + timedelta(hours=1)}
            )

        # Revoke the session immediately (frees slot)
        if device_id:
            DeviceSession.objects.filter(user=user, device_id=device_id).update(revoked_at=timezone.now())
            ActiveSession.objects.filter(user=user, device_id=device_id).delete()
        elif getattr(request, 'device_session', None):
            request.device_session.revoked_at = timezone.now()
            request.device_session.save(update_fields=['revoked_at'])

        # Invalidate refresh token if provided
        refresh_token = request.data.get('refresh')
        if refresh_token:
            try:
                payload = decode_token(refresh_token)
                ref_jti = payload.get('jti')
                if ref_jti:
                    TokenBlocklist.objects.get_or_create(
                        jti=ref_jti,
                        user=user,
                        defaults={'expires_at': timezone.now() + timedelta(days=30)}
                    )
            except Exception:
                pass

        # Audit log staff logout
        try:
            shop = Shop.objects.filter(owner=user).first() or getattr(
                ShopMember.objects.filter(user=user).select_related('shop').first(), 'shop', None
            )
            AuditLogEntry.objects.create(
                shop=shop,
                user=user,
                model_name='User',
                record_id=str(user.id),
                action=AuditAction.STAFF_LOGOUT,
                new_values={'device_id': device_id},
                notes='Logged out and revoked session'
            )
        except Exception:
            pass

        return Response({'message': 'Logged out successfully.'}, status=status.HTTP_200_OK)


class DeviceSessionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    SEC-02: Manage device sessions.
    Owner and platform admin can view all active devices with last_seen_at.
    Owner can revoke any device session to immediately free the device slot.
    """
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = DeviceSessionSerializer

    def get_queryset(self):
        user = self.request.user
        if user.is_superuser:
            return DeviceSession.objects.filter(revoked_at__isnull=True).order_by('-last_seen_at')

        # Shop owner can see all active devices in their shop
        owned_shop = Shop.objects.filter(owner=user).first()
        if owned_shop:
            return DeviceSession.objects.filter(
                shop=owned_shop,
                revoked_at__isnull=True
            ).order_by('-last_seen_at')

        # Employee sees their own active devices
        return DeviceSession.objects.filter(
            user=user,
            revoked_at__isnull=True
        ).order_by('-last_seen_at')

    @action(detail=True, methods=['post'], url_path='revoke')
    def revoke(self, request, pk=None):
        session = self.get_object()
        session.revoked_at = timezone.now()
        session.save(update_fields=['revoked_at'])

        # Invalidate any cached active tokens
        ActiveSession.objects.filter(user=session.user, device_id=session.device_id).delete()

        try:
            AuditLogEntry.objects.create(
                shop=session.shop,
                user=request.user,
                model_name='DeviceSession',
                record_id=str(session.id),
                action=AuditAction.DEVICE_REVOKED,
                notes=f"Device session {session.device_id[:8]} revoked by {mask_phone(request.user.phone)}"
            )
        except Exception:
            pass

        return Response({'message': 'Device session revoked successfully.'}, status=status.HTTP_200_OK)


class IsSuperUser(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superuser)


class PlatformAdminLoginView(APIView):
    """
    SEC-01: Platform admin superuser login requiring password + OTP and IP allowlist.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        ip = get_client_ip(request)

        # Check IP allowlist
        allowed_ips = getattr(settings, 'ADMIN_ALLOWED_IPS', None)
        if allowed_ips is None:
            allowed_ips = os.environ.get('ADMIN_ALLOWED_IPS', '')
        if allowed_ips and not is_ip_allowed(ip, allowed_ips):
            return Response(
                {'error': 'Admin access is restricted from this IP address.'},
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = PlatformAdminLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data['phone']
        password = serializer.validated_data['password']
        code = serializer.validated_data['code']

        user = User.objects.filter(phone=phone, is_superuser=True, is_active=True).first()
        if not user or not user.check_password(password):
            return Response({'error': 'Invalid credentials.'}, status=status.HTTP_401_UNAUTHORIZED)

        # Verify OTP
        otp_record = OTP.objects.filter(phone=phone, is_verified=False).order_by('-created_at').first()
        if not otp_record or otp_record.is_expired or otp_record.code != code:
            return Response({'error': 'Invalid or expired OTP.'}, status=status.HTTP_400_BAD_REQUEST)

        otp_record.is_verified = True
        otp_record.save(update_fields=['is_verified'])

        device_id = request.headers.get('X-Device-Id', str(uuid.uuid4()))
        tokens = generate_tokens_for_user(user, device_id=device_id)

        try:
            AuditLogEntry.objects.create(
                shop=None,
                user=user,
                model_name='User',
                record_id=str(user.id),
                action=AuditAction.STAFF_LOGIN,
                new_values={'ip': mask_ip(ip)},
                notes='Platform admin logged in via 2FA (password + OTP)'
            )
        except Exception:
            pass

        return Response({
            'tokens': tokens,
            'user': UserSerializer(user).data,
            'shop_id': str(user_shop.id) if user_shop else None,
        }, status=status.HTTP_200_OK)


class PlatformAdminShopViewSet(viewsets.ReadOnlyModelViewSet):
    """
    SEC-01, SEC-03: Platform admin shop management.
    Superuser-level access to view all shops, extend trials/plans, and suspend shops with mandatory audit reason.
    """
    permission_classes = [IsSuperUser]

    def get_queryset(self):
        if not self.request.user.is_superuser:
            raise exceptions.PermissionDenied("Only platform superusers can access this endpoint.")
        return Shop.objects.all().select_related('owner', 'subscription', 'subscription__plan')

    def list(self, request, *args, **kwargs):
        shops = self.get_queryset()
        data = []
        for s in shops:
            sub = getattr(s, 'subscription', None)
            active_devices = DeviceSession.objects.filter(shop=s, revoked_at__isnull=True).count()
            data.append({
                'id': str(s.id),
                'name': s.name,
                'prefix': s.prefix,
                'owner_phone': mask_phone(s.owner.phone) if s.owner else '',
                'subscription_status': sub.status if sub else 'NONE',
                'plan_name': sub.plan.name if sub and sub.plan else 'Trial',
                'active_devices': active_devices,
                'is_active': sub.status != SubscriptionStatus.SUSPENDED if sub else True,
                'created_at': s.created_at
            })
        return Response(data)

    @action(detail=True, methods=['post'], url_path='suspend')
    def suspend(self, request, pk=None):
        reason = request.data.get('reason', '').strip()
        if not reason:
            return Response({'error': 'A mandatory reason is required to suspend a shop.'}, status=status.HTTP_400_BAD_REQUEST)

        shop = self.get_object()
        sub = getattr(shop, 'subscription', None)
        if sub:
            sub.status = SubscriptionStatus.SUSPENDED
            sub.save(update_fields=['status'])

        # Revoke all device sessions for that shop
        DeviceSession.objects.filter(shop=shop).update(revoked_at=timezone.now())

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='Shop',
            record_id=str(shop.id),
            action=AuditAction.SHOP_SUSPENDED,
            notes=f"Shop suspended by platform admin. Reason: {reason}"
        )
        return Response({'message': f"Shop '{shop.name}' suspended successfully."}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='reactivate')
    def reactivate(self, request, pk=None):
        reason = request.data.get('reason', '').strip()
        if not reason:
            return Response({'error': 'A mandatory reason is required to reactivate a shop.'}, status=status.HTTP_400_BAD_REQUEST)

        shop = self.get_object()
        sub = getattr(shop, 'subscription', None)
        if sub:
            sub.status = SubscriptionStatus.ACTIVE
            sub.save(update_fields=['status'])

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='Shop',
            record_id=str(shop.id),
            action=AuditAction.SHOP_REACTIVATED,
            notes=f"Shop reactivated by platform admin. Reason: {reason}"
        )
        return Response({'message': f"Shop '{shop.name}' reactivated successfully."}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='extend-trial')
    def extend_trial(self, request, pk=None):
        days = request.data.get('days')
        reason = request.data.get('reason', '').strip()
        if not days or not reason:
            return Response({'error': 'Both days (int) and reason are required.'}, status=status.HTTP_400_BAD_REQUEST)

        shop = self.get_object()
        sub = getattr(shop, 'subscription', None)
        if not sub:
            return Response({'error': 'Shop has no subscription record.'}, status=status.HTTP_400_BAD_REQUEST)

        sub.trial_end += timedelta(days=int(days))
        if sub.status == SubscriptionStatus.EXPIRED:
            sub.status = SubscriptionStatus.TRIAL
            sub.save(update_fields=['trial_end', 'status'])
        else:
            sub.save(update_fields=['trial_end'])

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='Subscription',
            record_id=str(sub.id),
            action=AuditAction.UPDATE,
            notes=f"Trial extended by {days} days by platform admin. Reason: {reason}"
        )
        return Response({'message': f"Trial extended by {days} days."}, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='extend-plan')
    def extend_plan(self, request, pk=None):
        plan_id = request.data.get('plan_id')
        days = request.data.get('days')
        reason = str(request.data.get('reason', '')).strip()

        if not plan_id or not days or len(reason) < 10:
            return Response(
                {'error': 'plan_id, positive days, and reason (min 10 characters) are required.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            days_int = int(days)
            if days_int <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return Response({'error': 'days must be a positive integer.'}, status=status.HTTP_400_BAD_REQUEST)

        plan = Plan.objects.filter(id=plan_id).first()
        if not plan:
            return Response({'error': 'Plan not found.'}, status=status.HTTP_400_BAD_REQUEST)

        shop = self.get_object()
        sub = getattr(shop, 'subscription', None)
        if not sub:
            return Response({'error': 'Shop has no subscription record.'}, status=status.HTTP_400_BAD_REQUEST)

        old_values = {
            'plan_id': str(sub.plan_id) if sub.plan_id else None,
            'status': sub.status,
            'current_period_end': sub.current_period_end.isoformat() if sub.current_period_end else None,
        }

        now = timezone.now()
        base_end = sub.current_period_end if (sub.current_period_end and sub.current_period_end > now) else now
        sub.plan = plan
        sub.status = SubscriptionStatus.ACTIVE
        sub.current_period_start = sub.current_period_start or now
        sub.current_period_end = base_end + timedelta(days=days_int)
        sub.save(update_fields=['plan', 'status', 'current_period_start', 'current_period_end'])

        new_values = {
            'plan_id': str(sub.plan_id),
            'status': sub.status,
            'current_period_end': sub.current_period_end.isoformat(),
        }

        AuditLogEntry.objects.create(
            shop=shop,
            user=request.user,
            model_name='Subscription',
            record_id=str(sub.id),
            action=AuditAction.UPDATE,
            old_values=old_values,
            new_values=new_values,
            notes=f"Plan updated to {plan.name} and extended by {days_int} days. Reason: {reason}"
        )
        return Response({
            'message': f"Plan updated to {plan.name} and extended by {days_int} days.",
            'plan_id': str(plan.id),
            'status': sub.status,
            'current_period_end': sub.current_period_end.isoformat(),
        }, status=status.HTTP_200_OK)


class ActiveSessionsListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        sessions = ActiveSession.objects.filter(user=request.user).order_by('-last_activity')
        return Response(ActiveSessionSerializer(sessions, many=True).data)

    def delete(self, request):
        current_jti = getattr(request, 'auth_jti', None)
        other_sessions = ActiveSession.objects.filter(user=request.user).exclude(jti=current_jti)
        for s in other_sessions:
            TokenBlocklist.objects.get_or_create(
                jti=s.jti,
                user=request.user,
                defaults={'expires_at': timezone.now() + timedelta(hours=1)}
            )
        other_sessions.delete()
        return Response({'message': 'Terminated all other active sessions.'})
