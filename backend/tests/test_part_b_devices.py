import pytest
from datetime import timedelta
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User, OTP, DeviceSession
from shops.models import Shop, ShopMember, Role
from subscriptions.models import Plan, Subscription, SubscriptionStatus


@pytest.fixture
def part_b_setup(db):
    cache.clear()
    owner = User.objects.create_user(phone='+919800011111', full_name='Shop Owner')
    cashier = User.objects.create_user(phone='+919800022222', full_name='Counter Cashier')
    shop = Shop.objects.create(name='Device Test Shop', prefix='DTS', owner=owner)
    ShopMember.objects.create(shop=shop, user=owner, role=Role.OWNER)
    ShopMember.objects.create(shop=shop, user=cashier, role=Role.CASHIER)

    plan = Plan.objects.create(
        name='Standard',
        interval='MONTHLY',
        price_paise=29900,
        max_employee_logins=5,
        max_devices_per_login=2,
    )
    Subscription.objects.create(
        shop=shop,
        plan=plan,
        status=SubscriptionStatus.ACTIVE,
        trial_start=timezone.now(),
        trial_end=timezone.now() + timedelta(days=14),
    )
    return {'owner': owner, 'cashier': cashier, 'shop': shop}


@pytest.mark.django_db
def test_devices_endpoint_role_checks_and_revoke_401(part_b_setup):
    owner = part_b_setup['owner']
    cashier = part_b_setup['cashier']
    shop = part_b_setup['shop']

    client = APIClient()

    # Login owner on 2 devices using X-Device-ID header
    OTP.objects.create(phone=owner.phone, code='111111', expires_at=timezone.now() + timedelta(minutes=5))
    r1 = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': '111111'},
        HTTP_X_DEVICE_ID='11111111-1111-4111-8111-111111111111',
    )
    assert r1.status_code == 200
    token_d1 = r1.data['tokens']['access']

    OTP.objects.create(phone=owner.phone, code='222222', expires_at=timezone.now() + timedelta(minutes=5))
    r2 = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': '222222'},
        HTTP_X_DEVICE_ID='22222222-2222-4222-8222-222222222222',
    )
    assert r2.status_code == 200

    # 3rd device returns 409 Conflict with active device list
    OTP.objects.create(phone=owner.phone, code='333333', expires_at=timezone.now() + timedelta(minutes=5))
    r3 = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': '333333'},
        HTTP_X_DEVICE_ID='33333333-3333-4333-8333-333333333333',
    )
    assert r3.status_code == 409
    assert r3.data['error'] == 'This account is active on 2 devices. Log out from one to continue.'
    assert len(r3.data['active_devices']) == 2

    # Cashier logs in on 1 device
    OTP.objects.create(phone=cashier.phone, code='444444', expires_at=timezone.now() + timedelta(minutes=5))
    rc = client.post(
        '/api/auth/otp/verify/',
        {'phone': cashier.phone, 'code': '444444'},
        HTTP_X_DEVICE_ID='44444444-4444-4444-8444-444444444444',
    )
    assert rc.status_code == 200
    cashier_token = rc.data['tokens']['access']

    # Employee sees ONLY their own device on GET /api/devices/
    cashier_client = APIClient()
    cashier_client.credentials(HTTP_AUTHORIZATION=f'Bearer {cashier_token}')
    r_cashier_devs = cashier_client.get('/api/devices/')
    assert r_cashier_devs.status_code == 200
    assert len(r_cashier_devs.data) == 1
    assert r_cashier_devs.data[0]['device_id'] == '44444444-4444-4444-8444-444444444444'

    # Owner sees ALL 3 shop devices (2 owner + 1 cashier) on GET /api/devices/
    owner_client = APIClient()
    owner_client.credentials(HTTP_AUTHORIZATION=f'Bearer {token_d1}')
    r_owner_devs = owner_client.get('/api/devices/')
    assert r_owner_devs.status_code == 200
    assert len(r_owner_devs.data) == 3
    assert r_owner_devs.data[0]['user_phone'].startswith('******')

    # Owner revokes device 1 via POST /api/devices/{id}/revoke/
    d1_session = DeviceSession.objects.get(
        user=owner,
        device_id='11111111-1111-4111-8111-111111111111',
    )
    r_revoke = owner_client.post(f'/api/devices/{d1_session.id}/revoke/')
    assert r_revoke.status_code == 200

    # Revoked device gets 401 on next call
    r_next = owner_client.get('/api/devices/')
    assert r_next.status_code == 401

    # Revoke freed a slot -> 3rd device can now log in immediately
    OTP.objects.create(phone=owner.phone, code='555555', expires_at=timezone.now() + timedelta(minutes=5))
    r3_ok = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': '555555'},
        HTTP_X_DEVICE_ID='33333333-3333-4333-8333-333333333333',
    )
    assert r3_ok.status_code == 200
