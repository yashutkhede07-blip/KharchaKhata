import pytest
from datetime import timedelta
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from shops.models import Shop, ShopMember, Role
from subscriptions.models import Subscription, SubscriptionStatus, Plan
from accounts.models import OTP, DeviceSession
from billing.models import Bill, BillItem, PaymentMode, BillStatus
from inventory.models import Category, Item
from inventory.services import StockService

User = get_user_model()


@pytest.fixture
def auth_setup(db):
    owner_a = User.objects.create(phone='+919876543201')
    shop_a = Shop.objects.create(name='Shop Alpha', prefix='SHA', owner=owner_a)
    plan = Plan.objects.create(name='Standard Plan', price_paise=99900, max_devices_per_login=2)
    sub_a = Subscription.objects.create(
        shop=shop_a,
        plan=plan,
        status=SubscriptionStatus.ACTIVE,
        trial_start=timezone.now(),
        trial_end=timezone.now() + timedelta(days=14),
        current_period_start=timezone.now(),
        current_period_end=timezone.now() + timedelta(days=30),
        grace_end=timezone.now() + timedelta(days=35)
    )

    owner_b = User.objects.create(phone='+919876543202')
    shop_b = Shop.objects.create(name='Shop Beta', prefix='SHB', owner=owner_b)
    Subscription.objects.create(
        shop=shop_b,
        plan=plan,
        status=SubscriptionStatus.ACTIVE,
        trial_start=timezone.now(),
        trial_end=timezone.now() + timedelta(days=14)
    )

    # Cashier in shop A
    cashier_a = User.objects.create(phone='+919876543203')
    ShopMember.objects.create(shop=shop_a, user=cashier_a, role=Role.CASHIER)

    cat_a = Category.objects.create(shop=shop_a, name='Cigarettes')
    item_a = Item.objects.create(
        shop=shop_a, category=cat_a, name='Gold Flake', selling_price_paise=1500, cost_price_paise=1200
    )

    return {
        'owner_a': owner_a,
        'shop_a': shop_a,
        'sub_a': sub_a,
        'owner_b': owner_b,
        'shop_b': shop_b,
        'cashier_a': cashier_a,
        'item_a': item_a,
        'plan': plan
    }


@pytest.mark.django_db
def test_third_device_login_rejected_and_logout_frees_slot(auth_setup):
    """
    SEC-02:
    - Login on 3rd device blocked with clear message ("This account is already active on 2 devices. Log out from one device to continue.")
    - Logging out one device allows a new login immediately.
    """
    client = APIClient()
    phone = auth_setup['owner_a'].phone

    # Device 1 login
    otp1 = OTP.objects.create(phone=phone, code='111111', expires_at=timezone.now() + timedelta(minutes=5))
    resp1 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '111111', 'device_id': 'DEV_01'})
    assert resp1.status_code == 200

    # Device 2 login
    otp2 = OTP.objects.create(phone=phone, code='222222', expires_at=timezone.now() + timedelta(minutes=5))
    resp2 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '222222', 'device_id': 'DEV_02'})
    assert resp2.status_code == 200

    # Device 3 login (must be rejected!)
    otp3 = OTP.objects.create(phone=phone, code='333333', expires_at=timezone.now() + timedelta(minutes=5))
    resp3 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '333333', 'device_id': 'DEV_03'})
    assert resp3.status_code == 403
    assert resp3.data['error'] == "This account is already active on 2 devices. Log out from one device to continue."

    # Now logout Device 1
    client_dev1 = APIClient()
    client_dev1.credentials(HTTP_AUTHORIZATION=f"Bearer {resp1.data['tokens']['access']}")
    resp_logout = client_dev1.post('/api/auth/logout/', {'device_id': 'DEV_01'})
    assert resp_logout.status_code == 200

    # Device 3 can now log in immediately!
    otp4 = OTP.objects.create(phone=phone, code='444444', expires_at=timezone.now() + timedelta(minutes=5))
    resp4 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '444444', 'device_id': 'DEV_03'})
    assert resp4.status_code == 200
    assert 'tokens' in resp4.data


@pytest.mark.django_db
def test_revoke_device_from_settings_frees_slot(auth_setup):
    """
    SEC-02: Revoking a device from settings immediately frees the slot.
    """
    client = APIClient()
    phone = auth_setup['owner_a'].phone

    # Log in on DEV_01 and DEV_02
    OTP.objects.create(phone=phone, code='111111', expires_at=timezone.now() + timedelta(minutes=5))
    resp1 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '111111', 'device_id': 'DEV_01'})
    OTP.objects.create(phone=phone, code='222222', expires_at=timezone.now() + timedelta(minutes=5))
    client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '222222', 'device_id': 'DEV_02'})

    # 3rd device blocked
    OTP.objects.create(phone=phone, code='333333', expires_at=timezone.now() + timedelta(minutes=5))
    resp_block = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '333333', 'device_id': 'DEV_03'})
    assert resp_block.status_code == 403

    # Revoke DEV_01 via devices API
    client_auth = APIClient()
    client_auth.credentials(HTTP_AUTHORIZATION=f"Bearer {resp1.data['tokens']['access']}")
    session_dev1 = DeviceSession.objects.get(device_id='DEV_01', user=auth_setup['owner_a'])

    resp_revoke = client_auth.post(f'/api/auth/devices/{session_dev1.id}/revoke/')
    assert resp_revoke.status_code == 200

    # 3rd device can now log in immediately
    OTP.objects.create(phone=phone, code='444444', expires_at=timezone.now() + timedelta(minutes=5))
    resp_success = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '444444', 'device_id': 'DEV_03'})
    assert resp_success.status_code == 200


@pytest.mark.django_db
def test_refresh_token_reuse_revokes_all_sessions(auth_setup):
    """
    SEC-02: Refresh tokens are rotated on each use, and reuse of an old refresh token revokes all sessions.
    """
    client = APIClient()
    phone = auth_setup['owner_a'].phone

    # Login DEV_01
    OTP.objects.create(phone=phone, code='111111', expires_at=timezone.now() + timedelta(minutes=5))
    resp_login = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '111111', 'device_id': 'DEV_01'})
    old_refresh = resp_login.data['tokens']['refresh']

    # Also login DEV_02
    OTP.objects.create(phone=phone, code='222222', expires_at=timezone.now() + timedelta(minutes=5))
    client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '222222', 'device_id': 'DEV_02'})

    # 1st refresh with old_refresh (valid, rotates token)
    resp_refresh1 = client.post('/api/auth/token/refresh/', {'refresh': old_refresh})
    assert resp_refresh1.status_code == 200
    new_refresh = resp_refresh1.data['refresh']

    # Reuse of old_refresh token (attack simulation)
    resp_reuse = client.post('/api/auth/token/refresh/', {'refresh': old_refresh})
    assert resp_reuse.status_code == 403 or resp_reuse.status_code == 401

    # ALL sessions for this user must now be revoked!
    active_count = DeviceSession.objects.filter(
        user=auth_setup['owner_a'],
        revoked_at__isnull=True
    ).count()
    assert active_count == 0


@pytest.mark.django_db
def test_expired_shop_read_only_access(auth_setup):
    """
    SEC-03: Expired shop gets read-only access (login allowed, read allowed, write blocked with 403).
    """
    sub_a = auth_setup['sub_a']
    sub_a.status = SubscriptionStatus.EXPIRED
    sub_a.current_period_end = timezone.now() - timedelta(days=10)
    sub_a.grace_end = timezone.now() - timedelta(days=5)
    sub_a.save()

    client = APIClient()
    phone = auth_setup['owner_a'].phone

    # Login allowed in expired state
    OTP.objects.create(phone=phone, code='111111', expires_at=timezone.now() + timedelta(minutes=5))
    resp_login = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '111111', 'device_id': 'DEV_01'})
    assert resp_login.status_code == 200

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp_login.data['tokens']['access']}")

    # Reading bills/items allowed
    resp_read = client.get(f'/api/inventory/items/?shop_id={auth_setup["shop_a"].id}')
    assert resp_read.status_code == 200

    # Creating a new bill blocked with 403 server-side
    resp_write = client.post(f'/api/billing/bills/?shop_id={auth_setup["shop_a"].id}', {
        'payment_mode': 'CASH',
        'items': [{'item_id': str(auth_setup['item_a'].id), 'quantity': 1, 'unit_price_paise': 1500}]
    }, format='json')
    assert resp_write.status_code == 403


@pytest.mark.django_db
def test_suspended_shop_cannot_login(auth_setup):
    """
    SEC-03: Suspended shops cannot log in.
    """
    sub_a = auth_setup['sub_a']
    sub_a.status = SubscriptionStatus.SUSPENDED
    sub_a.save()

    client = APIClient()
    phone = auth_setup['owner_a'].phone

    OTP.objects.create(phone=phone, code='111111', expires_at=timezone.now() + timedelta(minutes=5))
    resp = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '111111', 'device_id': 'DEV_01'})
    assert resp.status_code == 403
    assert 'suspended' in resp.data['error'].lower()


@pytest.mark.django_db
def test_cross_tenant_isolation(auth_setup):
    """
    SEC-01: Shop A user cannot read or write Shop B data (tenant check in every queryset/permission).
    """
    client = APIClient()
    client.force_authenticate(user=auth_setup['owner_a'])

    # Owner A attempts to access Shop B bills
    resp_bills = client.get(f'/api/billing/bills/?shop_id={auth_setup["shop_b"].id}')
    assert resp_bills.status_code == 403

    # Owner A attempts to access Shop B inventory items
    resp_items = client.get(f'/api/inventory/items/?shop_id={auth_setup["shop_b"].id}')
    assert resp_items.status_code == 403

    # Owner A attempts to access Shop B cashbook
    resp_cash = client.get(f'/api/cashbook/today/?shop_id={auth_setup["shop_b"].id}')
    assert resp_cash.status_code == 403


@pytest.mark.django_db
def test_otp_lock_after_three_wrong_attempts(auth_setup):
    """
    SEC-04: OTP: expires in 5 minutes, 3 attempts max, then a 15-minute lock per phone.
    """
    client = APIClient()
    phone = auth_setup['owner_a'].phone

    OTP.objects.create(phone=phone, code='999999', expires_at=timezone.now() + timedelta(minutes=5))

    # Attempt 1
    r1 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000001'})
    assert r1.status_code == 400
    assert r1.data['remaining_attempts'] == 2

    # Attempt 2
    r2 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000002'})
    assert r2.status_code == 400
    assert r2.data['remaining_attempts'] == 1

    # Attempt 3 (locks)
    r3 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '000003'})
    assert r3.status_code == 429
    assert 'locked for 15 minutes' in r3.data['error']

    # Attempt 4 even with correct code is locked
    r4 = client.post('/api/auth/otp/verify/', {'phone': phone, 'code': '999999'})
    assert r4.status_code == 429


@pytest.mark.django_db
def test_offline_outbox_write_from_revoked_device_rejected(auth_setup):
    """
    SEC-02: Offline outbox write from a revoked device is rejected on sync and kept for review, not silently dropped.
    """
    client = APIClient()
    owner = auth_setup['owner_a']
    shop = auth_setup['shop_a']
    item = auth_setup['item_a']

    # Device is initially active
    session = DeviceSession.objects.create(
        user=owner,
        shop=shop,
        device_id='DEV_OFFLINE_01',
        revoked_at=timezone.now()  # revoked!
    )

    client.force_authenticate(user=owner)
    import uuid

    # Device tries to sync an offline bill
    resp_push = client.post('/api/sync/push/', {
        'device_id': 'DEV_OFFLINE_01',
        'operations': [{
            'idempotency_key': f'op_{uuid.uuid4()}',
            'entity_type': 'bill',
            'action': 'CREATE',
            'entity_id': str(uuid.uuid4()),
            'data': {
                'bill_number': 'OFF-001',
                'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 1500}],
                'payment_mode': 'CASH',
                'cash_amount_paise': 1500
            }
        }]
    }, format='json')

    # Must be rejected with 403 and revoked=True
    assert resp_push.status_code == 403
    assert resp_push.data['revoked'] is True
