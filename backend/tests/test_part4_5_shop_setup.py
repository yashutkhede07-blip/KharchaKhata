from django.core.files.uploadedfile import SimpleUploadedFile
import pytest
from rest_framework.test import APIClient

from accounts.models import User
from inventory.models import Item, StockLedgerEntry
from inventory.services import StockService
from shops.models import Role, Shop, ShopMember


@pytest.fixture
def setup_shops(db):
    owner_a = User.objects.create_user(phone='+919870001111', email='setupa@example.com', full_name='Owner A')
    shop_a = Shop.objects.create(name='Shop A', prefix='SA', owner=owner_a)
    ShopMember.objects.create(shop=shop_a, user=owner_a, role=Role.OWNER)

    owner_b = User.objects.create_user(phone='+919870002222', email='setupb@example.com', full_name='Owner B')
    shop_b = Shop.objects.create(name='Shop B', prefix='SB', owner=owner_b)
    ShopMember.objects.create(shop=shop_b, user=owner_b, role=Role.OWNER)

    return {'owner_a': owner_a, 'shop_a': shop_a, 'owner_b': owner_b, 'shop_b': shop_b}


@pytest.mark.django_db
def test_setup_cigarette_opening_stock_465_sticks_and_rupee_paise_conversion(setup_shops):
    owner_a = setup_shops['owner_a']
    shop_a = setup_shops['shop_a']
    owner_b = setup_shops['owner_b']
    shop_b = setup_shops['shop_b']

    client_a = APIClient()
    client_a.force_authenticate(user=owner_a)

    # Create cigarette product with rupee prices (converted once at API boundary to integer paise)
    r_create = client_a.post(
        f'/api/inventory/items/?shop_id={shop_a.id}',
        {
            'name_en': 'Classic Milds',
            'category_name': 'Cigarette',
            'selling_price': '18.50',
            'cost_price': '15.25',
            'unit': 'pack',
            'sticks_per_pack': 20,
            'packs_per_box': 10,
        },
        format='json',
    )
    assert r_create.status_code == 201
    item_id = r_create.data['id']
    assert r_create.data['selling_price_paise'] == 1850
    assert r_create.data['cost_price_paise'] == 1525

    # Opening stock: 2 boxes, 3 packs, 5 sticks with 20 sticks/pack and 10 packs/box = 465 sticks
    r_stock = client_a.post(
        f'/api/inventory/items/{item_id}/cigarette-purchase/?shop_id={shop_a.id}',
        {
            'boxes': 2,
            'packs': 3,
            'sticks': 5,
            'unit_cost_paise': 1525,
            'notes': 'Opening stock (shop setup)',
        },
        format='json',
    )
    assert r_stock.status_code == 201
    assert r_stock.data['quantity_delta'] == 465
    assert r_stock.data['current_stock'] == 465
    assert StockService.get_current_stock(item_id) == 465
    assert StockLedgerEntry.objects.filter(shop=shop_a, item_id=item_id, quantity_delta=465).exists()

    # Shop A setup data is NOT visible to Shop B
    client_b = APIClient()
    client_b.force_authenticate(user=owner_b)
    r_b_items = client_b.get(f'/api/inventory/items/?shop_id={shop_b.id}')
    assert r_b_items.status_code == 200
    assert len(r_b_items.data) == 0

    r_b_cross = client_b.get(f'/api/inventory/items/?shop_id={shop_a.id}')
    assert r_b_cross.status_code == 403


@pytest.mark.django_db
def test_bulk_import_preview_with_bad_row_saves_nothing_and_reports_row_number(setup_shops):
    owner_a = setup_shops['owner_a']
    shop_a = setup_shops['shop_a']

    csv_content = (
        "Name,Hindi Name,Category,Unit,Selling Price,Cost Price,MRP,Barcode,Initial Stock\n"
        "Good Soda,,Cold Drink,pc,20,15,20,89011111,10\n"
        ",,Chips,pack,10,8,10,89022222,5\n"
    ).encode('utf-8')
    csv_file = SimpleUploadedFile('setup_import.csv', csv_content, content_type='text/csv')

    client_a = APIClient()
    client_a.force_authenticate(user=owner_a)

    r_preview = client_a.post(
        f'/api/inventory/items/bulk-preview/?shop_id={shop_a.id}',
        {'file': csv_file},
        format='multipart',
    )
    assert r_preview.status_code == 200
    assert r_preview.data['valid_count'] == 1
    assert r_preview.data['error_count'] == 1
    assert r_preview.data['error_rows'][0]['row_number'] == 3
    assert len(r_preview.data['error_rows'][0]['errors']) >= 1

    # Nothing saved in DB before owner confirms
    assert Item.objects.filter(shop=shop_a).count() == 0
    assert StockLedgerEntry.objects.filter(shop=shop_a).count() == 0
