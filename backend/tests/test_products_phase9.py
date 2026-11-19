import io
import csv
import pytest
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model
from shops.models import Shop, ShopMember, Role
from inventory.models import Item, ItemVariant, ProductPriceHistory, ProductCategory, ProductUnit, StockLedgerEntry, StockMovementReason
from billing.models import Bill, BillItem, PaymentMode

User = get_user_model()

@pytest.fixture
def test_setup():
    owner = User.objects.create(phone='+919876500001', full_name='Owner User')
    cashier = User.objects.create(phone='+919876500002', full_name='Cashier User')
    shop = Shop.objects.create(name='Test Retail Shop', owner=owner, prefix='TRS')
    ShopMember.objects.create(shop=shop, user=cashier, role=Role.CASHIER)

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)

    cashier_client = APIClient()
    cashier_client.force_authenticate(user=cashier)

    return {
        'owner': owner,
        'cashier': cashier,
        'shop': shop,
        'owner_client': owner_client,
        'cashier_client': cashier_client,
    }

@pytest.mark.django_db
def test_product_dual_language_and_fields(test_setup):
    shop = test_setup['shop']
    client = test_setup['owner_client']

    payload = {
        'shop': str(shop.id),
        'name_en': 'Gold Flake Kings',
        'name_hi': 'गोल्ड फ्लेक किंग्स',
        'category_name': ProductCategory.CIGARETTE,
        'brand': 'ITC',
        'variant_flavor': 'Regular',
        'pack_size': '10s',
        'unit': ProductUnit.PACK,
        'selling_price_paise': 18000,
        'cost_price_paise': 15000,
        'mrp_paise': 18000,
        'barcode': '8901234567890',
        'hsn_code': '2402',
        'is_active': True,
    }

    resp = client.post('/api/inventory/items/', payload, format='json')
    assert resp.status_code == 201
    data = resp.json()
    assert data['name_en'] == 'Gold Flake Kings'
    assert data['name_hi'] == 'गोल्ड फ्लेक किंग्स'
    assert data['brand'] == 'ITC'
    assert data['unit'] == 'pack'
    assert data['mrp_paise'] == 18000
    assert data['barcode'] == '8901234567890'

    # Check barcode uniqueness per shop
    duplicate_payload = payload.copy()
    duplicate_payload['name_en'] = 'Different Item'
    resp2 = client.post('/api/inventory/items/', duplicate_payload, format='json')
    assert resp2.status_code == 400

@pytest.mark.django_db
def test_price_history_logging_and_bill_immutability(test_setup):
    shop = test_setup['shop']
    owner = test_setup['owner']
    client = test_setup['owner_client']

    item = Item.objects.create(
        shop=shop,
        name='Classic Milds',
        name_en='Classic Milds',
        selling_price_paise=2000,
        cost_price_paise=1600,
        is_active=True
    )

    # 1. Create a historical bill sold at ₹20.00
    bill = Bill.objects.create(
        shop=shop,
        bill_number='TRS-DEV01-001',
        device_id='DEV01',
        local_sequence=1,
        total_amount_paise=2000,
        final_amount_paise=2000,
        payment_mode=PaymentMode.CASH,
        created_by=owner
    )
    bill_item = BillItem.objects.create(
        bill=bill,
        item=item,
        item_name=item.name,
        quantity=1,
        unit_price_paise=2000,
        subtotal_paise=2000
    )

    # 2. Update price from ₹20.00 to ₹22.00
    update_resp = client.patch(f'/api/inventory/items/{item.id}/', {
        'selling_price_paise': 2200,
        'price_change_note': 'Manufacturer price hike'
    }, format='json')
    assert update_resp.status_code == 200

    # 3. Verify ProductPriceHistory record created
    history = ProductPriceHistory.objects.filter(item=item)
    assert history.count() == 1
    h = history.first()
    assert h.old_price_paise == 2000
    assert h.new_price_paise == 2200
    assert h.changed_by == owner

    # 4. Verify past bill item is completely unchanged (PROD-05)
    bill_item.refresh_from_db()
    assert bill_item.unit_price_paise == 2000
    assert bill_item.subtotal_paise == 2000

@pytest.mark.django_db
def test_soft_deactivation_for_sold_product(test_setup):
    shop = test_setup['shop']
    owner = test_setup['owner']
    client = test_setup['owner_client']

    item = Item.objects.create(
        shop=shop,
        name='Thums Up 250ml',
        selling_price_paise=2000,
        is_active=True
    )

    # Record historical bill item
    bill = Bill.objects.create(
        shop=shop,
        bill_number='TRS-DEV01-002',
        device_id='DEV01',
        local_sequence=2,
        total_amount_paise=2000,
        final_amount_paise=2000,
        payment_mode=PaymentMode.CASH,
        created_by=owner
    )
    BillItem.objects.create(
        bill=bill,
        item=item,
        item_name=item.name,
        quantity=1,
        unit_price_paise=2000,
        subtotal_paise=2000
    )

    # Attempt delete via API (PROD-06)
    del_resp = client.delete(f'/api/inventory/items/{item.id}/')
    assert del_resp.status_code in [200, 204]

    # Item must still exist in DB, but with is_active=False
    item.refresh_from_db()
    assert item.is_active is False
    assert item.deleted_at is not None

@pytest.mark.django_db
def test_parent_child_variants(test_setup):
    shop = test_setup['shop']
    client = test_setup['owner_client']

    # Parent product
    parent = Item.objects.create(
        shop=shop,
        name='Maggi Noodles',
        name_en='Maggi Noodles',
        category_name=ProductCategory.MAGGI_SNACKS,
        selling_price_paise=1400,
        cost_price_paise=1100
    )

    # Create child variant 1 (Masala)
    v1_resp = client.post(f'/api/inventory/items/{parent.id}/variants/', {
        'name': 'Masala',
        'selling_price_paise': 1400,
        'cost_price_paise': 1100,
        'mrp_paise': 1400,
        'barcode': 'MAGGI-MASALA-01'
    }, format='json')
    assert v1_resp.status_code == 201

    # Create child variant 2 (Special Chicken) with independent pricing
    v2_resp = client.post(f'/api/inventory/items/{parent.id}/variants/', {
        'name': 'Special Chicken',
        'selling_price_paise': 2000,
        'cost_price_paise': 1500,
        'mrp_paise': 2000,
        'barcode': 'MAGGI-CHICKEN-01'
    }, format='json')
    assert v2_resp.status_code == 201

    variants = parent.variants.all()
    assert variants.count() == 2
    assert variants.filter(name='Special Chicken').first().selling_price_paise == 2000

@pytest.mark.django_db
def test_reorder_quick_items(test_setup):
    shop = test_setup['shop']
    client = test_setup['owner_client']

    i1 = Item.objects.create(shop=shop, name='Chai', selling_price_paise=1000)
    i2 = Item.objects.create(shop=shop, name='Samosa', selling_price_paise=1500)

    reorder_payload = {
        'items': [
            {'id': str(i2.id), 'order': 1},
            {'id': str(i1.id), 'order': 2},
        ]
    }

    resp = client.post('/api/inventory/items/reorder-quick-items/', reorder_payload, format='json')
    assert resp.status_code == 200

    i1.refresh_from_db()
    i2.refresh_from_db()
    assert i2.is_quick_add is True
    assert i2.quick_add_order == 1
    assert i1.is_quick_add is True
    assert i1.quick_add_order == 2

@pytest.mark.django_db
def test_bulk_import_preview_and_commit(test_setup):
    shop = test_setup['shop']
    client = test_setup['owner_client']

    # Generate CSV with 1 valid row and 1 invalid row (missing name)
    csv_content = (
        "Name,Hindi Name,Category,Unit,Selling Price,Cost Price,MRP,Barcode,Initial Stock\n"
        "Lays Magic Masala,लेज मसाला,Chips,pack,20,16,20,89020001,50\n"
        ",,Chips,pack,10,8,10,89020002,20\n" # Missing name
    )
    csv_file = io.BytesIO(csv_content.encode('utf-8'))
    csv_file.name = 'products_test.csv'

    # Step 1: Preview (PROD-04)
    preview_resp = client.post('/api/inventory/items/bulk-preview/', {'file': csv_file}, format='multipart')
    assert preview_resp.status_code == 200
    preview_data = preview_resp.json()
    assert preview_data['total_rows'] == 2
    assert preview_data['valid_count'] == 1
    assert preview_data['error_count'] == 1
    assert len(preview_data['error_rows']) == 1
    assert "English name" in preview_data['error_rows'][0]['errors'][0]

    # Verify nothing was written to DB yet!
    assert Item.objects.filter(shop=shop, name='Lays Magic Masala').count() == 0

    # Step 2: Commit confirmed valid items
    commit_payload = {
        'items': preview_data['preview_rows']
    }
    commit_resp = client.post('/api/inventory/items/bulk-commit/', commit_payload, format='json')
    assert commit_resp.status_code == 201

    # Verify item and opening stock were created in DB
    item = Item.objects.filter(shop=shop, name='Lays Magic Masala').first()
    assert item is not None
    assert item.selling_price_paise == 2000
    assert item.barcode == '89020001'

    # Verify stock ledger entry was created for initial stock
    stock_entry = StockLedgerEntry.objects.filter(shop=shop, item=item).first()
    assert stock_entry is not None
    assert stock_entry.quantity_delta == 50
    assert stock_entry.reason == StockMovementReason.INITIAL_STOCK
