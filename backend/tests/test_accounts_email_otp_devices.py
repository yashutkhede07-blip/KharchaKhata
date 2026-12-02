import re
from datetime import timedelta
import pytest
from django.core import mail
from django.core.cache import cache
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import DeviceSession, OTP, User
from accounts.otp.sms_stub import SMSOTPSender
from shops.models import Role, Shop, ShopMember


def _extract_code_from_outbox(index: int = -1) -> str:
    msg = mail.outbox[index]
    match = re.search(r'\b(\d{6})\b', msg.subject + ' ' + msg.body)
    assert match is not None, f"Could not extract 6-digit code from email: {msg.subject} / {msg.body}"
    return match.group(1)


@pytest.mark.django_db
def test_signup_email_otp_and_duplicate_phone_rejected():
    cache.clear()
    mail.outbox.clear()
    client = APIClient()

    signup_payload = {
        'shop_name': 'Ramesh Kirana',
        'owner_name': 'Ramesh Sharma',
        'phone': '9876543210',
        'email': 'ramesh@example.com',
        'owner_pin': '2580',
    }

    # 1. Request signup OTP -> delivered via Django email backend
    r_send = client.post('/api/auth/signup/otp/send/', signup_payload, format='json')
    assert r_send.status_code == 200
    assert r_send.data['phone'] == '+919876543210'
    assert len(mail.outbox) == 1
    assert mail.outbox[0].to == ['ramesh@example.com']

    # Verify OTP row is hashed in DB (plain code is NOT stored)
    code = _extract_code_from_outbox()
    otp_row = OTP.objects.get(phone='+919876543210')
    assert otp_row.code == ''
    assert code not in otp_row.code_hash
    assert otp_row.verify_code(code) is True

    # 2. Complete signup with OTP + E.164 phone normalization
    r_verify = client.post(
        '/api/auth/signup/verify/',
        {**signup_payload, 'code': code},
        format='json',
        HTTP_X_DEVICE_ID='dev-signup-001',
    )
    assert r_verify.status_code == 201
    assert r_verify.data['user']['phone'] == '+919876543210'
    assert r_verify.data['user']['email'] == 'ramesh@example.com'
    assert r_verify.data['role'] == 'owner'
    assert 'access' in r_verify.data['tokens']

    shop = Shop.objects.get(id=r_verify.data['shop_id'])
    assert shop.owner.phone == '+919876543210'
    assert shop.owner_pin == '2580'
    assert ShopMember.objects.filter(shop=shop, user=shop.owner, role=Role.OWNER).exists()

    # 3. Duplicate phone signup rejected with exact prompt message
    dup_payload = {
        'shop_name': 'Another Shop',
        'owner_name': 'Other Owner',
        'phone': '+919876543210',
        'email': 'other@example.com',
        'owner_pin': '1234',
    }
    r_dup = client.post('/api/auth/signup/otp/send/', dup_payload, format='json')
    assert r_dup.status_code == 400
    assert r_dup.data['error'] == 'This phone number already has a shop. Log in instead.'

    # 4. Duplicate email across owners rejected
    dup_email_payload = {
        'shop_name': 'Email Dup Shop',
        'owner_name': 'Another Person',
        'phone': '9876543219',
        'email': 'ramesh@example.com',
        'owner_pin': '1234',
    }
    r_dup_email = client.post('/api/auth/signup/otp/send/', dup_email_payload, format='json')
    assert r_dup_email.status_code == 400

    # 5. DB unique constraint enforces one shop per owner
    owner_user = User.objects.get(phone='+919876543210')
    with pytest.raises(IntegrityError):
        Shop.objects.create(name='Second Shop', prefix='SEC', owner=owner_user)


@pytest.mark.django_db
def test_otp_stored_hashed_never_plain():
    cache.clear()
    mail.outbox.clear()
    owner = User.objects.create_user(phone='+919811112222', email='hashed@example.com', full_name='Hash Owner')
    Shop.objects.create(name='Hash Shop', prefix='HS', owner=owner)

    client = APIClient()
    resp = client.post('/api/auth/otp/send/', {'phone': '9811112222'}, format='json')
    assert resp.status_code == 200
    assert len(mail.outbox) == 1

    plain_code = _extract_code_from_outbox()
    otp_row = OTP.objects.filter(phone='+919811112222').latest('created_at')
    assert otp_row.code == ''
    assert otp_row.code_hash != ''
    assert otp_row.code_hash != plain_code
    assert plain_code not in otp_row.code_hash
    assert otp_row.verify_code(plain_code) is True


@pytest.mark.django_db
def test_otp_lock_after_three_wrong_attempts_per_email_and_phone():
    cache.clear()
    mail.outbox.clear()
    owner = User.objects.create_user(phone='+919822223333', email='lockme@example.com', full_name='Lock Owner')
    Shop.objects.create(name='Lock Shop', prefix='LS', owner=owner)

    client = APIClient()
    r_send = client.post('/api/auth/otp/send/', {'phone': '+919822223333'}, format='json')
    assert r_send.status_code == 200
    real_code = _extract_code_from_outbox()

    # 2 wrong attempts -> 400 with decremented remaining_attempts
    r1 = client.post('/api/auth/otp/verify/', {'phone': '+919822223333', 'code': '000001'}, format='json')
    assert r1.status_code == 400
    assert r1.data['remaining_attempts'] == 2

    r2 = client.post('/api/auth/otp/verify/', {'phone': '+919822223333', 'code': '000002'}, format='json')
    assert r2.status_code == 400
    assert r2.data['remaining_attempts'] == 1

    # 3rd wrong attempt triggers 15-minute lock -> 429
    r3 = client.post('/api/auth/otp/verify/', {'phone': '+919822223333', 'code': '000003'}, format='json')
    assert r3.status_code == 429
    assert '15 minutes' in r3.data['error']

    # Even valid code is rejected while locked
    r4 = client.post('/api/auth/otp/verify/', {'phone': '+919822223333', 'code': real_code}, format='json')
    assert r4.status_code == 429

    # Sending OTP again for that email or phone is also locked
    r_resend = client.post('/api/auth/otp/send/', {'phone': '+919822223333'}, format='json')
    assert r_resend.status_code == 429


@pytest.mark.django_db
def test_send_otp_rate_limit_per_email():
    cache.clear()
    mail.outbox.clear()
    owner = User.objects.create_user(phone='+919833334444', email='ratelimit@example.com', full_name='Rate Owner')
    Shop.objects.create(name='Rate Shop', prefix='RS', owner=owner)

    client = APIClient()
    for _ in range(3):
        r = client.post('/api/auth/otp/send/', {'phone': '9833334444'}, format='json')
        assert r.status_code == 200

    r4 = client.post('/api/auth/otp/send/', {'phone': '9833334444'}, format='json')
    assert r4.status_code == 429
    assert 'Too many OTP requests' in r4.data['error']


@pytest.mark.django_db
def test_third_login_returns_409_and_resolving_completes_login():
    cache.clear()
    mail.outbox.clear()
    owner = User.objects.create_user(phone='+919844445555', email='devices@example.com', full_name='Device Owner')
    shop = Shop.objects.create(name='Multi Device Shop', prefix='MDS', owner=owner)
    ShopMember.objects.create(shop=shop, user=owner, role=Role.OWNER)

    client = APIClient()

    # Login device 1
    client.post('/api/auth/otp/send/', {'phone': owner.phone}, format='json')
    c1 = _extract_code_from_outbox()
    r1 = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': c1, 'device_name': 'Counter Android'},
        format='json',
        HTTP_X_DEVICE_ID='dev-1',
        REMOTE_ADDR='192.168.1.10',
    )
    assert r1.status_code == 200

    # Login device 2
    client.post('/api/auth/otp/send/', {'phone': owner.phone}, format='json')
    c2 = _extract_code_from_outbox()
    r2 = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': c2, 'device_name': 'Owner Laptop'},
        format='json',
        HTTP_X_DEVICE_ID='dev-2',
        REMOTE_ADDR='10.0.0.25',
    )
    assert r2.status_code == 200

    # Login device 3 -> 409 Conflict with device list & masked IPs
    client.post('/api/auth/otp/send/', {'phone': owner.phone}, format='json')
    c3 = _extract_code_from_outbox()
    r3 = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': c3, 'device_name': 'Backup Tablet'},
        format='json',
        HTTP_X_DEVICE_ID='dev-3',
    )
    assert r3.status_code == 409
    assert r3.data['error'] == 'This account is active on 2 devices. Log out from one to continue.'
    assert len(r3.data['active_devices']) == 2
    assert r3.data['conflict_token']

    dev1_entry = next(d for d in r3.data['active_devices'] if d['device_id'] == 'dev-1')
    assert dev1_entry['device_name'] == 'Counter Android'
    assert dev1_entry['masked_ip'] == '192.168.***.***'
    assert dev1_entry['last_seen_at']

    # Choose dev-1 to log out -> immediately revokes dev-1 and completes dev-3 login
    r_resolve = client.post(
        '/api/auth/devices/resolve-conflict/',
        {
            'conflict_token': r3.data['conflict_token'],
            'device_session_id': dev1_entry['id'],
        },
        format='json',
    )
    assert r_resolve.status_code == 200
    assert 'tokens' in r_resolve.data

    # dev-1 token now returns 401 on next API call
    dev1_client = APIClient()
    dev1_client.credentials(HTTP_AUTHORIZATION=f"Bearer {r1.data['tokens']['access']}")
    assert dev1_client.get('/api/devices/').status_code == 401

    # dev-3 token works
    dev3_client = APIClient()
    dev3_client.credentials(HTTP_AUTHORIZATION=f"Bearer {r_resolve.data['tokens']['access']}")
    r_devs = dev3_client.get('/api/devices/')
    assert r_devs.status_code == 200
    active_ids = {d['device_id'] for d in r_devs.data}
    assert active_ids == {'dev-2', 'dev-3'}


@pytest.mark.django_db
def test_logout_revokes_session_and_next_api_call_returns_401():
    cache.clear()
    mail.outbox.clear()
    owner = User.objects.create_user(phone='+919855556666', email='logout@example.com', full_name='Logout Owner')
    Shop.objects.create(name='Logout Shop', prefix='LGS', owner=owner)

    client = APIClient()
    client.post('/api/auth/otp/send/', {'phone': owner.phone}, format='json')
    code = _extract_code_from_outbox()
    r_login = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner.phone, 'code': code},
        format='json',
        HTTP_X_DEVICE_ID='dev-logout-1',
    )
    assert r_login.status_code == 200
    access = r_login.data['tokens']['access']
    refresh = r_login.data['tokens']['refresh']

    auth_client = APIClient()
    auth_client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
    assert auth_client.get('/api/devices/').status_code == 200

    # Logout revokes DeviceSession and blocklists token
    r_logout = auth_client.post('/api/auth/logout/', {'refresh': refresh}, format='json')
    assert r_logout.status_code == 200

    session = DeviceSession.objects.get(user=owner, device_id='dev-logout-1')
    assert session.revoked_at is not None

    # Next API call strictly returns 401
    r_after = auth_client.get('/api/devices/')
    assert r_after.status_code == 401


@pytest.mark.django_db
def test_phone_and_email_mismatch_fails_otp_verification():
    cache.clear()
    mail.outbox.clear()
    owner_a = User.objects.create_user(phone='+919866667777', email='ownera@example.com', full_name='Owner A')
    Shop.objects.create(name='Shop A', prefix='SA', owner=owner_a)
    owner_b = User.objects.create_user(phone='+919877778888', email='ownerb@example.com', full_name='Owner B')
    Shop.objects.create(name='Shop B', prefix='SB', owner=owner_b)

    client = APIClient()
    client.post('/api/auth/otp/send/', {'phone': owner_a.phone}, format='json')
    code_a = _extract_code_from_outbox()

    # Attempt login verifying owner_a's phone + OTP with owner_b's email -> rejected
    r_mismatch = client.post(
        '/api/auth/otp/verify/',
        {'phone': owner_a.phone, 'email': 'ownerb@example.com', 'code': code_a},
        format='json',
    )
    assert r_mismatch.status_code == 400
    assert 'do not match' in r_mismatch.data['error'].lower()

    # Attempt signup verify with mismatched phone/email after OTP issued
    mail.outbox.clear()
    r_signup_send = client.post(
        '/api/auth/signup/otp/send/',
        {
            'shop_name': 'Fresh Shop',
            'owner_name': 'Fresh Owner',
            'phone': '9888889999',
            'email': 'fresh@example.com',
            'owner_pin': '4321',
        },
        format='json',
    )
    assert r_signup_send.status_code == 200
    code_fresh = _extract_code_from_outbox()

    r_signup_mismatch = client.post(
        '/api/auth/signup/verify/',
        {
            'shop_name': 'Fresh Shop',
            'owner_name': 'Fresh Owner',
            'phone': '9888889999',
            'email': 'wrongemail@example.com',
            'owner_pin': '4321',
            'code': code_fresh,
        },
        format='json',
    )
    assert r_signup_mismatch.status_code == 400
    assert 'do not match' in r_signup_mismatch.data['error'].lower()


def test_sms_otp_sender_stub():
    sender = SMSOTPSender()
    assert sender.send_otp('+919876543210', '123456') is False
