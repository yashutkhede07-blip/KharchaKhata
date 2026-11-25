import pytest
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

    # OTP stored with E.164 phone
    otp = OTP.objects.filter(phone=f'{E164_PREFIX}9876543210').first()
    assert otp is not None
    assert len(otp.code) == 6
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
    client.post('/api/auth/otp/send', {'phone': phone_raw}, format='json')
    otp = OTP.objects.filter(phone=phone_e164).latest('created_at')

    # Incorrect OTP
    bad_resp = client.post('/api/auth/otp/verify', {'phone': phone_raw, 'code': '000000'}, format='json')
    assert bad_resp.status_code == 400
    assert bad_resp.json()['remaining_attempts'] == 2

    # Correct OTP
    good_resp = client.post('/api/auth/otp/verify', {'phone': phone_raw, 'code': otp.code}, format='json')
    assert good_resp.status_code == 200
    data = good_resp.json()
    assert 'tokens' in data
    assert 'access' in data['tokens']
    assert 'refresh' in data['tokens']
    # User stored with E.164
    assert data['user']['phone'] == phone_e164
