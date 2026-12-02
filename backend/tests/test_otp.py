import pytest
from unittest.mock import patch
from django.core.cache import cache
from accounts.models import OTP, User

E164_PREFIX = '+91'

@pytest.mark.django_db
def test_send_otp_success(client):
    cache.clear()
    response = client.post('/api/auth/otp/send', {'phone': '9876543210'}, format='json')
    assert response.status_code == 200
    # Phone in response is now returned as E.164
    assert response.json()['phone'] == f'{E164_PREFIX}9876543210'

    # OTP stored hashed (never plaintext) with E.164 phone
    otp = OTP.objects.filter(phone=f'{E164_PREFIX}9876543210').first()
    assert otp is not None
    assert otp.code == ''
    assert len(otp.code_hash) > 20
    assert not otp.is_expired

@pytest.mark.django_db
def test_send_otp_rate_limiting(client):
    cache.clear()
    phone = '9876543211'
    for _ in range(3):
        resp = client.post('/api/auth/otp/send', {'phone': phone}, format='json')
        assert resp.status_code == 200

    # 4th attempt should be rate-limited
    resp = client.post('/api/auth/otp/send', {'phone': phone}, format='json')
    assert resp.status_code == 429
    assert 'Too many OTP requests' in resp.json()['error']

@pytest.mark.django_db
def test_verify_otp_flow(client):
    cache.clear()
    phone_raw = '9876543212'
    phone_e164 = f'{E164_PREFIX}{phone_raw}'
    sent_codes = []

    def capture_send(self_or_phone, *args, **kwargs):
        # Supports sms send_otp(phone, code)
        sent_codes.append(args[-1] if args else self_or_phone)
        return True

    with patch('accounts.sms.console.ConsoleSMSBackend.send_otp', side_effect=capture_send):
        client.post('/api/auth/otp/send', {'phone': phone_raw}, format='json')

    otp = OTP.objects.filter(phone=phone_e164).latest('created_at')
    assert otp.code == ''
    assert len(sent_codes) == 1
    raw_code = sent_codes[0]

    # Incorrect OTP
    bad_resp = client.post('/api/auth/otp/verify', {'phone': phone_raw, 'code': '000000'}, format='json')
    assert bad_resp.status_code == 400
    assert bad_resp.json()['remaining_attempts'] == 2

    # Correct OTP
    good_resp = client.post('/api/auth/otp/verify', {'phone': phone_raw, 'code': raw_code}, format='json')
    assert good_resp.status_code == 200
    data = good_resp.json()
    assert 'tokens' in data
    assert 'access' in data['tokens']
    assert 'refresh' in data['tokens']
    # User stored with E.164
    assert data['user']['phone'] == phone_e164
