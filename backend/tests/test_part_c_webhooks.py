import hmac
import hashlib
import json
import pytest
from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from shops.models import Shop
from subscriptions.models import Plan, Subscription, SubscriptionStatus, WebhookEvent
from subscriptions.tasks import process_webhook_event


@pytest.fixture
def webhook_setup(db):
    owner = User.objects.create_user(phone='+919811112222')
    shop = Shop.objects.create(name='Webhook Shop', prefix='WHS', owner=owner)
    plan = Plan.objects.create(name='Standard Monthly', interval='MONTHLY', price_paise=29900)
    sub = Subscription.objects.create(
        shop=shop,
        plan=plan,
        status=SubscriptionStatus.TRIAL,
        trial_start=timezone.now(),
        trial_end=timezone.now() + timedelta(days=7),
        razorpay_subscription_id='sub_rzp_test_1',
    )
    return {'owner': owner, 'shop': shop, 'plan': plan, 'sub': sub}


@pytest.mark.django_db
def test_razorpay_webhook_async_idempotent_and_bad_signature(webhook_setup):
    client = APIClient()
    payload = {
        'event': 'subscription.charged',
        'event_id': 'evt_partc_001',
        'payload': {'subscription': {'entity': {'id': 'sub_rzp_test_1'}}},
    }
    raw_body = json.dumps(payload)
    good_sig = hmac.new(b'test_secret', raw_body.encode('utf-8'), hashlib.sha256).hexdigest()

    # Bad signature rejected and NOT stored in WebhookEvent
    bad_resp = client.post(
        '/api/subscriptions/webhook/razorpay/',
        data=raw_body,
        content_type='application/json',
        HTTP_X_RAZORPAY_SIGNATURE='invalid_sig',
    )
    assert bad_resp.status_code == 400
    assert WebhookEvent.objects.filter(event_id='evt_partc_001').count() == 0

    # Valid signature stores raw WebhookEvent, returns 200 immediately, and enqueues async_task
    with patch('subscriptions.views.async_task') as mock_async:
        r1 = client.post(
            '/api/subscriptions/webhook/razorpay/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=good_sig,
        )
        assert r1.status_code == 200
        assert r1.data['queued'] is True
        mock_async.assert_called_once_with('subscriptions.tasks.process_webhook_event', 'evt_partc_001')

    assert WebhookEvent.objects.filter(event_id='evt_partc_001').count() == 1
    assert process_webhook_event('evt_partc_001') is True

    sub = webhook_setup['sub']
    sub.refresh_from_db()
    assert sub.status == SubscriptionStatus.ACTIVE

    # Duplicate delivery does NOT re-enqueue or re-process
    with patch('subscriptions.views.async_task') as mock_async:
        r2 = client.post(
            '/api/subscriptions/webhook/razorpay/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=good_sig,
        )
        assert r2.status_code == 200
        assert r2.data['queued'] is False
        mock_async.assert_not_called()

    assert process_webhook_event('evt_partc_001') is False


@pytest.mark.django_db
def test_play_billing_async_and_task_failure_keeps_raw_event(webhook_setup):
    client = APIClient()
    client.force_authenticate(user=webhook_setup['owner'])
    shop = webhook_setup['shop']

    body = json.dumps({'purchase_token': 'play_tok_999', 'product_id': 'Standard Monthly', 'event_id': 'play_evt_001'})

    # Bad Play Billing signature rejected and NOT stored
    bad_resp = client.post(
        f'/api/subscriptions/play-billing/verify/?shop_id={shop.id}',
        data=body,
        content_type='application/json',
        HTTP_X_PLAY_SIGNATURE='bad_sig',
    )
    assert bad_resp.status_code == 400
    assert WebhookEvent.objects.filter(event_id='play_evt_001').count() == 0

    # Valid call stores raw event and enqueues task
    with patch('subscriptions.views.async_task') as mock_async:
        ok_resp = client.post(
            f'/api/subscriptions/play-billing/verify/?shop_id={shop.id}',
            data=body,
            content_type='application/json',
        )
        assert ok_resp.status_code == 200
        assert ok_resp.data['queued'] is True
        mock_async.assert_called_once_with('subscriptions.tasks.process_webhook_event', 'play_evt_001')

    # Task failure leaves raw event stored (processed=False) for retry
    with patch('subscriptions.services.SubscriptionService.verify_play_billing', side_effect=RuntimeError('Google API timeout')):
        with pytest.raises(RuntimeError, match='Google API timeout'):
            process_webhook_event('play_evt_001')

    ev = WebhookEvent.objects.get(event_id='play_evt_001')
    assert ev.processed is False
    assert 'Google API timeout' in ev.last_error

    # Retry succeeds
    assert process_webhook_event('play_evt_001') is True
    ev.refresh_from_db()
    assert ev.processed is True
    assert ev.last_error == ''
