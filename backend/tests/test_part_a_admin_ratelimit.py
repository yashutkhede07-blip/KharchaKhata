import pytest
from datetime import timedelta
from unittest.mock import patch
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User, OTP
from audit.models import AuditLogEntry, AuditAction
from shops.models import Shop
from subscriptions.models import Plan, Subscription, SubscriptionStatus


@pytest.fixture
def part_a_setup(db):
    cache.clear()
    admin = User.objects.create_superuser(phone='+919999900001', password='adminpass123')
    owner = User.objects.create_user(phone='+919876500001')
    shop = Shop.objects.create(name='Test Kirana', prefix='TK', owner=owner)
    plan_basic = Plan.objects.create(
        name='Basic',
        interval='MONTHLY',
        price_paise=19900,
        max_employee_logins=3,
        max_devices_per_login=2,
    )
    plan_pro = Plan.objects.create(
        name='Pro',
        interval='MONTHLY',
        price_paise=49900,
        max_employee_logins=10,
        max_devices_per_login=4,
    )
    sub = Subscription.objects.create(
        shop=shop,
        plan=plan_basic,
        status=SubscriptionStatus.TRIAL,
        trial_start=timezone.now(),
        trial_end=timezone.now() + timedelta(days=7),
    )
    return {
        'admin': admin,
        'owner': owner,
        'shop': shop,
        'plan_basic': plan_basic,
        'plan_pro': plan_pro,
        'sub': sub,
    }


@pytest.mark.django_db
@override_settings(ADMIN_ALLOWED_IPS='10.0.0.0/24,192.168.1.50', TRUSTED_PROXY_IPS='127.0.0.10')
def test_admin_ip_allowlist_middleware(part_a_setup):
    client = APIClient()
    client.force_authenticate(user=part_a_setup['admin'])

    # Disallowed IP gets 403 with no details on /admin/ and /api/platform-admin/shops/
    r_admin_bad = client.get('/admin/', REMOTE_ADDR='203.0.113.5')
    assert r_admin_bad.status_code == 403
    assert r_admin_bad.content == b''

    r_api_bad = client.get('/api/platform-admin/shops/', REMOTE_ADDR='203.0.113.5')
    assert r_api_bad.status_code == 403
    assert r_api_bad.content == b''

    # Spoofed X-Forwarded-For from untrusted source is ignored -> still 403
    r_spoof = client.get(
        '/api/platform-admin/shops/',
        REMOTE_ADDR='203.0.113.5',
        HTTP_X_FORWARDED_FOR='192.168.1.50',
    )
    assert r_spoof.status_code == 403

    # Allowed CIDR IP passes
    r_api_ok = client.get('/api/platform-admin/shops/', REMOTE_ADDR='10.0.0.42')
    assert r_api_ok.status_code == 200

    # Allowed IP on /admin/ passes middleware (302 redirect to admin login or 200)
    r_admin_ok = client.get('/admin/', REMOTE_ADDR='192.168.1.50')
    assert r_admin_ok.status_code != 403

    # Real client IP via trusted proxy passes
    r_proxy_ok = client.get(
        '/api/platform-admin/shops/',
        REMOTE_ADDR='127.0.0.10',
        HTTP_X_FORWARDED_FOR='192.168.1.50',
    )
    assert r_proxy_ok.status_code == 200


@pytest.mark.django_db
@override_settings(ADMIN_ALLOWED_IPS='127.0.0.1')
def test_extend_plan_action(part_a_setup):
    shop = part_a_setup['shop']
    plan_pro = part_a_setup['plan_pro']
    url = f'/api/platform-admin/shops/{shop.id}/extend-plan/'

    # Non-admin gets 403
    owner_client = APIClient()
    owner_client.force_authenticate(user=part_a_setup['owner'])
    r_non_admin = owner_client.post(
        url,
        {'plan_id': str(plan_pro.id), 'days': 30, 'reason': 'Paid offline via UPI transfer'},
        format='json',
        REMOTE_ADDR='127.0.0.1',
    )
    assert r_non_admin.status_code == 403

    admin_client = APIClient()
    admin_client.force_authenticate(user=part_a_setup['admin'])

    # Missing or short reason returns 400
    r_missing = admin_client.post(
        url,
        {'plan_id': str(plan_pro.id), 'days': 30},
        format='json',
        REMOTE_ADDR='127.0.0.1',
    )
    assert r_missing.status_code == 400

    r_short = admin_client.post(
        url,
        {'plan_id': str(plan_pro.id), 'days': 30, 'reason': 'short'},
        format='json',
        REMOTE_ADDR='127.0.0.1',
    )
    assert r_short.status_code == 400

    # Valid call updates subscription and writes AuditLogEntry with old/new values and admin user
    r_ok = admin_client.post(
        url,
        {'plan_id': str(plan_pro.id), 'days': 30, 'reason': 'Upgraded and extended for 30 days'},
        format='json',
        REMOTE_ADDR='127.0.0.1',
    )
    assert r_ok.status_code == 200

    sub = Subscription.objects.get(shop=shop)
    assert sub.plan_id == plan_pro.id
    assert sub.status == SubscriptionStatus.ACTIVE
    assert sub.current_period_end > timezone.now() + timedelta(days=29)

    audit = AuditLogEntry.objects.filter(
        shop=shop,
        user=part_a_setup['admin'],
        model_name='Subscription',
        action=AuditAction.UPDATE,
    ).order_by('-created_at').first()
    assert audit is not None
    assert audit.old_values['plan_id'] == str(part_a_setup['plan_basic'].id)
    assert audit.new_values['plan_id'] == str(plan_pro.id)


@pytest.mark.django_db
def test_otp_ratelimit_and_lock_expiry_with_time_freeze(part_a_setup):
    cache.clear()
    client = APIClient()
    phone = '+919876500001'

    # 3 send-OTP requests succeed, 4th in window is blocked by django-ratelimit
    for _ in range(3):
        r = client.post('/api/auth/otp/send/', {'phone': phone}, format='json', REMOTE_ADDR='127.0.0.5')
        assert r.status_code == 200
    r4_send = client.post('/api/auth/otp/send/', {'phone': phone}, format='json', REMOTE_ADDR='127.0.0.5')
    assert r4_send.status_code == 429

    # Test wrong verify attempts -> lock -> expires after 15 minutes
    cache.clear()
    t0 = timezone.now()
    with patch('django.utils.timezone.now', return_value=t0):
        OTP.objects.create(phone=phone, code='654321', expires_at=t0 + timedelta(minutes=5))

        assert client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000001'}, format='json').status_code == 400
        assert client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000002'}, format='json').status_code == 400
        assert client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000003'}, format='json').status_code == 429
        # 4th wrong verify is locked
        assert client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000004'}, format='json').status_code == 429

    # Still locked at +14 minutes
    with patch('django.utils.timezone.now', return_value=t0 + timedelta(minutes=14)):
        r_still_locked = client.post('/api/auth/otp/send/', {'phone': phone}, format='json')
        assert r_still_locked.status_code == 429

    # Lock expires after 15 minutes
    with patch('django.utils.timezone.now', return_value=t0 + timedelta(minutes=15, seconds=1)):
        r_unlocked = client.post('/api/auth/otp/send/', {'phone': phone}, format='json')
        assert r_unlocked.status_code == 200
