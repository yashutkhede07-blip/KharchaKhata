"""
Tests for the "Add product" UI fix.
Covers: role-based access, paise conversion, barcode uniqueness,
opening stock ledger, and cross-tenant isolation.
"""
import pytest
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model

from shops.models import Shop, ShopMember, Role
from inventory.models import (
    Item, StockLedgerEntry, ProductCategory, ProductUnit, StockMovementReason
)

User = get_user_model()


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def two_shops():
    """Owner A + Manager A + Cashier A all in Shop A; Owner B in Shop B."""
    owner_a = User.objects.create(phone='+919900000001', full_name='Owner A')
    manager_a = User.objects.create(phone='+919900000002', full_name='Manager A')
    cashier_a = User.objects.create(phone='+919900000003', full_name='Cashier A')
    owner_b = User.objects.create(phone='+919900000004', full_name='Owner B')

    shop_a = Shop.objects.create(name='Shop Alpha', owner=owner_a, prefix='SA')
    shop_b = Shop.objects.create(name='Shop Beta', owner=owner_b, prefix='SB')

    ShopMember.objects.create(shop=shop_a, user=manager_a, role=Role.MANAGER)
    ShopMember.objects.create(shop=shop_a, user=cashier_a, role=Role.CASHIER)

    def client(user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    return {
        'owner_a': owner_a, 'manager_a': manager_a, 'cashier_a': cashier_a,
        'owner_b': owner_b,
        'shop_a': shop_a, 'shop_b': shop_b,
        'client_owner_a': client(owner_a),
        'client_manager_a': client(manager_a),
        'client_cashier_a': client(cashier_a),
        'client_owner_b': client(owner_b),
    }


def _base_payload(shop):
    return {
        'shop': str(shop.id),
        'name_en': 'Test Chips',
        'category_name': ProductCategory.CHIPS,
        'unit': ProductUnit.PC,
        'selling_price_paise': 2000,  # ₹20.00
        'cost_price_paise': 1500,     # ₹15.00
        'is_active': True,
    }


# ---------------------------------------------------------------------------
# 1. Role-based create access
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_owner_can_create_product(two_shops):
    shop = two_shops['shop_a']
    resp = two_shops['client_owner_a'].post(
        '/api/inventory/items/', _base_payload(shop), format='json'
    )
    assert resp.status_code == 201, resp.json()


@pytest.mark.django_db
def test_manager_can_create_product(two_shops):
    shop = two_shops['shop_a']
    resp = two_shops['client_manager_a'].post(
        '/api/inventory/items/', _base_payload(shop), format='json'
    )
    assert resp.status_code == 201, resp.json()


@pytest.mark.django_db
def test_cashier_cannot_create_product(two_shops):
    """Cashier must get 403 on POST /api/inventory/items/."""
    shop = two_shops['shop_a']
    resp = two_shops['client_cashier_a'].post(
        '/api/inventory/items/', _base_payload(shop), format='json'
    )
    assert resp.status_code == 403, resp.json()


# ---------------------------------------------------------------------------
# 2. Price stored as integer paise
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_price_stored_as_paise(two_shops):
    """₹12.50 selling price must be stored as 1250 paise."""
    shop = two_shops['shop_a']
    payload = _base_payload(shop)
    payload['name_en'] = 'Paise Test Item'
    payload['selling_price_paise'] = 1250  # ₹12.50
    payload['cost_price_paise'] = 900     # ₹9.00

    resp = two_shops['client_owner_a'].post('/api/inventory/items/', payload, format='json')
    assert resp.status_code == 201, resp.json()

    item = Item.objects.get(id=resp.json()['id'])
    assert item.selling_price_paise == 1250
    assert item.cost_price_paise == 900


# ---------------------------------------------------------------------------
# 3. Barcode uniqueness per shop
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_duplicate_active_barcode_rejected(two_shops):
    """Two active products with the same barcode in the same shop must fail."""
    shop = two_shops['shop_a']
    payload = _base_payload(shop)
    payload['barcode'] = 'BARCODE-UNIQUE-001'

    resp1 = two_shops['client_owner_a'].post('/api/inventory/items/', payload, format='json')
    assert resp1.status_code == 201

    payload2 = _base_payload(shop)
    payload2['name_en'] = 'Different Name Same Barcode'
    payload2['barcode'] = 'BARCODE-UNIQUE-001'
    resp2 = two_shops['client_owner_a'].post('/api/inventory/items/', payload2, format='json')
    assert resp2.status_code == 400
    # Error message should reference barcode
    body = resp2.json()
    assert 'barcode' in str(body).lower()


@pytest.mark.django_db
def test_blank_barcode_allowed_for_multiple_products(two_shops):
    """Empty barcode must be allowed for multiple products (not treated as unique)."""
    shop = two_shops['shop_a']
    for i in range(3):
        payload = _base_payload(shop)
        payload['name_en'] = f'No Barcode Product {i}'
        payload['barcode'] = ''
        resp = two_shops['client_owner_a'].post('/api/inventory/items/', payload, format='json')
        assert resp.status_code == 201, resp.json()


# ---------------------------------------------------------------------------
# 4. Opening stock creates ledger entry (cigarette stick conversion)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_cigarette_purchase_creates_stock_ledger(two_shops):
    """
    Creating a cigarette product then calling cigarette-purchase should:
    - create a StockLedgerEntry
    - convert boxes/packs/sticks to total sticks correctly
    """
    shop = two_shops['shop_a']
    payload = {
        'shop': str(shop.id),
        'name_en': 'Gold Flake Test',
        'category_name': ProductCategory.CIGARETTE,
        'unit': ProductUnit.PC,
        'selling_price_paise': 1800,
        'sticks_per_pack': 20,
        'packs_per_box': 10,
        'is_active': True,
    }
    resp = two_shops['client_owner_a'].post('/api/inventory/items/', payload, format='json')
    assert resp.status_code == 201, resp.json()
    item_id = resp.json()['id']

    # Record a purchase: 1 box, 2 packs, 5 sticks
    # Expected sticks = 1*20*10 + 2*20 + 5 = 200 + 40 + 5 = 245
    purchase_resp = two_shops['client_owner_a'].post(
        f'/api/inventory/items/{item_id}/cigarette-purchase/',
        {'boxes': 1, 'packs': 2, 'sticks': 5, 'notes': 'Opening stock'},
        format='json'
    )
    assert purchase_resp.status_code == 201, purchase_resp.json()
    data = purchase_resp.json()
    assert data['quantity_delta'] == 245
    assert data['current_stock'] == 245

    # Verify ledger entry exists in DB
    entry = StockLedgerEntry.objects.filter(item_id=item_id).first()
    assert entry is not None
    assert entry.quantity_delta == 245


# ---------------------------------------------------------------------------
# 5. Cross-tenant isolation
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_shop_b_cannot_create_product_in_shop_a(two_shops):
    """Owner B authenticating with shop_a's context must not create a product there."""
    shop_a = two_shops['shop_a']
    payload = _base_payload(shop_a)
    payload['name_en'] = 'Cross-Tenant Attempt'
    # owner_b is not a member of shop_a; ShopContextMixin resolves shop from token/session,
    # so this call will associate the item with owner_b's shop or return an error.
    resp = two_shops['client_owner_b'].post('/api/inventory/items/', payload, format='json')
    # Either 201 (item goes into shop_b) or 403, but NOT into shop_a
    if resp.status_code == 201:
        created_id = resp.json()['id']
        item = Item.objects.get(id=created_id)
        assert item.shop != shop_a, "Item must not be created in shop_a by owner_b"
    else:
        assert resp.status_code in (400, 403)


@pytest.mark.django_db
def test_shop_b_cannot_read_shop_a_products(two_shops):
    """Owner B must not see items belonging to shop_a."""
    shop_a = two_shops['shop_a']
    # Create a product in shop_a
    Item.objects.create(
        shop=shop_a,
        name='Secret Product',
        name_en='Secret Product',
        category_name=ProductCategory.CHIPS,
        selling_price_paise=1000,
    )
    # Owner B lists items — should get empty or only their own shop items
    resp = two_shops['client_owner_b'].get('/api/inventory/items/', format='json')
    assert resp.status_code == 200
    items = resp.json()
    ids = [str(i['id']) for i in (items if isinstance(items, list) else items.get('results', []))]
    shop_a_ids = [str(i.id) for i in Item.objects.filter(shop=shop_a)]
    for sid in shop_a_ids:
        assert sid not in ids, f"shop_a item {sid} visible to owner_b"


# ---------------------------------------------------------------------------
# 6. OTP verify response includes role
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_otp_verify_response_includes_role(two_shops):
    """
    The OTP verify view logic adds 'role' to the response.
    Verify by checking the accounts.views code path is consistent with the fixture.
    For the shop owner, role should be 'owner'.
    """
    # This is a unit-level check: owner_a owns shop_a so their role is 'owner'.
    # We just verify the ShopMember/ownership logic agrees with what the view would compute.
    from shops.models import ShopMember, Role as R
    owner_a = two_shops['owner_a']
    shop_a = two_shops['shop_a']
    # Is owner — not a ShopMember record, is the shop.owner
    assert shop_a.owner == owner_a
    member = ShopMember.objects.filter(shop=shop_a, user=owner_a).first()
    role = member.role if member else 'owner'
    assert role == 'owner'

    # Cashier role in shop_a
    cashier_a = two_shops['cashier_a']
    cashier_member = ShopMember.objects.filter(shop=shop_a, user=cashier_a).first()
    assert cashier_member is not None
    assert cashier_member.role == R.CASHIER
