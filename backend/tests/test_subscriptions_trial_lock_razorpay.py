import hashlib
import hmac
import io
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from inventory.models import Category, Item
from ledgers.models import Supplier
from shops.models import Role, Shop, ShopMember
from subscriptions.models import Plan, PlanInterval, Subscription, SubscriptionStatus, WebhookEvent
from subscriptions.services import SubscriptionService
from subscriptions.tasks import process_webhook_event


@pytest.fixture
def trial_lock_setup(db):
    owner = User.objects.create_user(phone='+919899001122', email='subowner@example.com', full_name='Sub Owner')
    shop = Shop.objects.create(name='Trial Lock Shop', prefix='TLS', owner=owner)
    ShopMember.objects.create(shop=shop, user=owner, role=Role.OWNER)

    monthly = Plan.objects.create(
        name='Monthly',
        interval=PlanInterval.MONTHLY,
        price_paise=29900,
        max_employee_logins=3,
        max_devices_per_login=2,
        is_best_value=False,
    )
    quarterly = Plan.objects.create(
        name='Quarterly',
        interval=PlanInterval.QUARTERLY,
        price_paise=79900,
        max_employee_logins=5,
        max_devices_per_login=3,
        is_best_value=False,
    )
    yearly = Plan.objects.create(
        name='Yearly',
        interval=PlanInterval.YEARLY,
        price_paise=249900,
        max_employee_logins=10,
        max_devices_per_login=5,
        is_best_value=True,
    )

    category = Category.objects.create(shop=shop, name='Cigarette')
    item = Item.objects.create(
        shop=shop,
        category=category,
        name='Gold Flake Kings',
        selling_price_paise=1800,
        cost_price_paise=1500,
    )
    supplier = Supplier.objects.create(shop=shop, name='ITC Distributor', phone='+919899001133')

    return {
        'owner': owner,
        'shop': shop,
        'monthly': monthly,
        'quarterly': quarterly,
        'yearly': yearly,
        'item': item,
        'supplier': supplier,
    }


@pytest.mark.django_db
def test_trial_writable_on_day_6_locked_on_day_8_and_exports_stay_200(trial_lock_setup):
    owner = trial_lock_setup['owner']
    shop = trial_lock_setup['shop']
    item = trial_lock_setup['item']
    supplier = trial_lock_setup['supplier']

    t0 = timezone.now()
    with patch('django.utils.timezone.now', return_value=t0):
        sub = SubscriptionService.create_trial_subscription(shop)
        assert (sub.trial_end - sub.trial_start).days == 7

    client = APIClient()
    client.force_authenticate(user=owner)

    # Day 6: writable
    day6 = t0 + timedelta(days=6)
    with patch('django.utils.timezone.now', return_value=day6):
        r_day6_product = client.post(
            f'/api/inventory/items/?shop_id={shop.id}',
            {'name': 'Day 6 Soda', 'selling_price_paise': 2000, 'cost_price_paise': 1500},
            format='json',
        )
        assert r_day6_product.status_code == 201

    # Day 8: locked (403 SUBSCRIPTION_REQUIRED on all writes)
    day8 = t0 + timedelta(days=8)
    with patch('django.utils.timezone.now', return_value=day8):
        # POST to bills -> 403 SUBSCRIPTION_REQUIRED
        r_bill = client.post(
            f'/api/billing/bills/?shop_id={shop.id}',
            {
                'payment_mode': 'CASH',
                'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 1800}],
            },
            format='json',
        )
        assert r_bill.status_code == 403
        assert r_bill.data['code'] == 'SUBSCRIPTION_REQUIRED'

        # POST to products -> 403 SUBSCRIPTION_REQUIRED
        r_prod = client.post(
            f'/api/inventory/items/?shop_id={shop.id}',
            {'name': 'Day 8 Blocked', 'selling_price_paise': 1000, 'cost_price_paise': 800},
            format='json',
        )
        assert r_prod.status_code == 403
        assert r_prod.data['code'] == 'SUBSCRIPTION_REQUIRED'

        # POST to purchases (supplier ledger) -> 403 SUBSCRIPTION_REQUIRED
        r_purch = client.post(
            f'/api/ledgers/suppliers/{supplier.id}/entries/?shop_id={shop.id}',
            {'entry_type': 'PURCHASE', 'amount_paise': 50000, 'notes': 'Stock purchase'},
            format='json',
        )
        assert r_purch.status_code == 403
        assert r_purch.data['code'] == 'SUBSCRIPTION_REQUIRED'

        # Reads and exports still return 200 and data is never deleted
        assert client.get(f'/api/inventory/items/?shop_id={shop.id}').status_code == 200
        assert client.get(f'/api/subscriptions/current/?shop_id={shop.id}').status_code == 200
        assert client.get(f'/api/reports/sales-summary/?shop_id={shop.id}').status_code == 200
        assert client.post(f'/api/reports/export/?shop_id={shop.id}', {'format': 'EXCEL'}, format='json').status_code in (200, 201)
        assert Item.objects.filter(shop=shop).count() == 2


@pytest.mark.django_db
def test_plans_endpoint_exposes_limits_and_best_value_on_yearly(trial_lock_setup):
    client = APIClient()
    resp = client.get('/api/subscriptions/plans/')
    assert resp.status_code == 200
    intervals = {p['interval']: p for p in resp.data}
    assert {'MONTHLY', 'QUARTERLY', 'YEARLY'}.issubset(intervals.keys())
    assert intervals['YEARLY']['is_best_value'] is True
    assert intervals['YEARLY']['max_devices_per_login'] == 5
    assert intervals['YEARLY']['max_employee_logins'] == 10


@pytest.mark.django_db
@override_settings(
    RAZORPAY_KEY_ID='rzp_test_env_key',
    RAZORPAY_KEY_SECRET='rzp_test_env_secret',
    RAZORPAY_WEBHOOK_SECRET='rzp_webhook_secret_test',
)
def test_razorpay_checkout_bad_sig_idempotent_webhook_and_unlock(trial_lock_setup):
    owner = trial_lock_setup['owner']
    shop = trial_lock_setup['shop']
    yearly = trial_lock_setup['yearly']

    # Start with an expired/locked trial (day 8)
    t0 = timezone.now() - timedelta(days=8)
    sub = Subscription.objects.create(
        shop=shop,
        status=SubscriptionStatus.TRIAL,
        trial_start=t0,
        trial_end=t0 + timedelta(days=7),
    )
    assert sub.is_write_allowed() is False

    client = APIClient()
    client.force_authenticate(user=owner)

    # 1. Create Razorpay checkout order using env keys
    fake_order_resp = io.BytesIO(json.dumps({'id': 'order_rzp_test_123', 'amount': yearly.price_paise, 'currency': 'INR'}).encode('utf-8'))
    with patch('urllib.request.urlopen', return_value=fake_order_resp):
        r_checkout = client.post(
            f'/api/subscriptions/checkout/?shop_id={shop.id}',
            {'plan_id': str(yearly.id)},
            format='json',
        )
    assert r_checkout.status_code == 200
    assert r_checkout.data['order_id'] == 'order_rzp_test_123'
    assert r_checkout.data['key_id'] == 'rzp_test_env_key'
    assert r_checkout.data['amount_paise'] == yearly.price_paise

    # 2. Bad webhook signature rejected & NOT stored in WebhookEvent
    webhook_payload = {
        'event': 'order.paid',
        'event_id': 'evt_rzp_unlock_001',
        'payload': {
            'order': {
                'entity': {
                    'id': 'order_rzp_test_123',
                    'notes': {'shop_id': str(shop.id), 'plan_id': str(yearly.id)},
                }
            }
        },
    }
    raw_body = json.dumps(webhook_payload)
    bad_sig_resp = client.post(
        '/api/subscriptions/webhook/razorpay/',
        data=raw_body,
        content_type='application/json',
        HTTP_X_RAZORPAY_SIGNATURE='wrong_signature',
    )
    assert bad_sig_resp.status_code == 400
    assert WebhookEvent.objects.filter(event_id='evt_rzp_unlock_001').count() == 0

    # 3. Valid webhook stores raw payload in WebhookEvent, returns 200, processes once
    good_sig = hmac.new(
        b'rzp_webhook_secret_test',
        raw_body.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()

    with patch('subscriptions.views.async_task') as mock_async:
        r_hook1 = client.post(
            '/api/subscriptions/webhook/razorpay/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=good_sig,
        )
        assert r_hook1.status_code == 200
        assert r_hook1.data['queued'] is True
        mock_async.assert_called_once_with('subscriptions.tasks.process_webhook_event', 'evt_rzp_unlock_001')

    assert process_webhook_event('evt_rzp_unlock_001') is True

    # Duplicate webhook delivery does not re-queue or re-process
    with patch('subscriptions.views.async_task') as mock_async:
        r_hook2 = client.post(
            '/api/subscriptions/webhook/razorpay/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_RAZORPAY_SIGNATURE=good_sig,
        )
        assert r_hook2.status_code == 200
        assert r_hook2.data['queued'] is False
        mock_async.assert_not_called()

    assert process_webhook_event('evt_rzp_unlock_001') is False

    # 4. Shop is now unlocked and active for the plan period
    sub.refresh_from_db()
    assert sub.status == SubscriptionStatus.ACTIVE
    assert sub.plan_id == yearly.id
    assert sub.is_write_allowed() is True

    r_unlocked_write = client.post(
        f'/api/inventory/items/?shop_id={shop.id}',
        {'name': 'Unlocked Product', 'selling_price_paise': 1500, 'cost_price_paise': 1000},
        format='json',
    )
    assert r_unlocked_write.status_code == 201
