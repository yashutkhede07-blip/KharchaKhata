import re
import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import User
from inventory.models import Item
from shops.models import Shop


@pytest.mark.django_db
def test_new_shop_starts_with_zero_products():
    cache.clear()
    mail.outbox.clear()

    # 1. Direct model creation starts with zero products
    owner = User.objects.create_user(phone='+919812345670', email='zero1@example.com', full_name='Zero Owner')
    shop = Shop.objects.create(name='Empty Shop', prefix='ES', owner=owner)
    assert Item.all_objects.filter(shop=shop).count() == 0

    # 2. Full signup flow starts with zero products
    client = APIClient()
    payload = {
        'shop_name': 'Fresh Signup Store',
        'owner_name': 'Fresh Owner',
        'phone': '9812345671',
        'email': 'zero2@example.com',
        'owner_pin': '1234',
    }
    assert client.post('/api/auth/signup/otp/send/', payload, format='json').status_code == 200
    msg = mail.outbox[-1]
    code = re.search(r'\b(\d{6})\b', msg.subject + ' ' + msg.body).group(1)

    r_verify = client.post('/api/auth/signup/verify/', {**payload, 'code': code}, format='json')
    assert r_verify.status_code == 201
    shop_id = r_verify.data['shop_id']
    assert Item.all_objects.filter(shop_id=shop_id).count() == 0
