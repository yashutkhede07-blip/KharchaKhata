import pytest
from rest_framework import exceptions
from rest_framework.test import APIClient

from accounts.models import User
from shops.models import Shop, Role, ShopMember
from accounts.authentication import generate_tokens_for_user
from inventory.models import Item, ProductCategory, StockMovementReason, StockLedgerEntry
from inventory.services import StockService
from inventory.reports import InventoryReportService


@pytest.fixture
def shop_setup(db):
    owner = User.objects.create(phone='9811199991')
    shop = Shop.objects.create(name='Gupta Paan & Cigarette Corner', prefix='GPCC', owner=owner)
    tokens = generate_tokens_for_user(owner)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {tokens["access"]}')
    return {'owner': owner, 'shop': shop, 'client': client}


@pytest.mark.django_db
def test_cigarette_model_defaults_and_helpers(shop_setup):
    shop = shop_setup['shop']
    item = Item.objects.create(
        shop=shop,
        name='Classic Regular',
        category_name=ProductCategory.CIGARETTE,
        selling_price_paise=1800,
        cost_price_paise=1500,
    )

    # Defaults check
    assert item.sticks_per_pack == 20
    assert item.packs_per_box == 10
    assert item.low_stock_threshold_boxes == 2
    assert item.sticks_per_box() == 200

    # Editable by owner
    item.sticks_per_pack = 10
    item.packs_per_box = 20
    item.low_stock_threshold_boxes = 3
    item.save()
    item.refresh_from_db()
    assert item.sticks_per_pack == 10
    assert item.packs_per_box == 20
    assert item.low_stock_threshold_boxes == 3
    assert item.sticks_per_box() == 200


@pytest.mark.django_db
def test_cigarette_purchase_sale_and_derived_display(shop_setup):
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = Item.objects.create(
        shop=shop,
        name='Gold Flake Kings',
        category_name=ProductCategory.CIGARETTE,
        selling_price_paise=1900,
        cost_price_paise=1600,
        sticks_per_pack=20,
        packs_per_box=10,
    )

    # 1. Purchase entry: owner enters 3 boxes
    # System converts to sticks: 3 boxes * 10 packs/box * 20 sticks/pack = 600 sticks
    entry = StockService.record_cigarette_purchase(
        shop=shop,
        item=item,
        boxes=3,
        packs=0,
        sticks=0,
        user=owner,
        unit_cost_paise=1600,
    )

    assert entry.quantity_delta == 600
    assert entry.reason == StockMovementReason.PURCHASE
    # Source of truth is stored as sticks integer, not boxes
    assert StockService.get_current_stock(item.id) == 600

    # 2. Sale: POS sells 25 sticks
    sale_entry = StockService.sell_cigarette(
        shop=shop,
        item=item,
        boxes=0,
        packs=0,
        sticks=25,
        user=owner,
        reference_id='BILL-001',
    )
    assert sale_entry.quantity_delta == -25
    assert sale_entry.reason == StockMovementReason.SALE

    total_sticks = StockService.get_current_stock(item.id)
    assert total_sticks == 575

    # 3. Derived display verification:
    # 575 total sticks:
    # sticks_per_box = 20 * 10 = 200
    # boxes = 575 // 200 = 2
    # remainder = 575 % 200 = 175
    # packs = 175 // 20 = 8
    # loose_sticks = 175 % 20 = 15
    breakdown = item.breakdown_sticks(total_sticks)
    assert breakdown['boxes'] == 2
    assert breakdown['packs'] == 8
    assert breakdown['sticks'] == 15
    assert breakdown['total_sticks'] == 575
    assert breakdown['display'] == "2 box, 8 pack, 15 stick"


@pytest.mark.django_db
def test_selling_more_sticks_than_available_is_rejected(shop_setup):
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = Item.objects.create(
        shop=shop,
        name='Navy Cut',
        category_name=ProductCategory.CIGARETTE,
        selling_price_paise=1200,
        cost_price_paise=1000,
        sticks_per_pack=20,
        packs_per_box=10,
    )

    # Buy 1 box = 200 sticks
    StockService.record_cigarette_purchase(
        shop=shop,
        item=item,
        boxes=1,
        packs=0,
        sticks=0,
        user=owner,
    )
    assert StockService.get_current_stock(item.id) == 200

    # Attempt to sell 201 sticks -> must be rejected
    with pytest.raises(exceptions.ValidationError) as exc_info:
        StockService.sell_cigarette(
            shop=shop,
            item=item,
            boxes=0,
            packs=0,
            sticks=201,
            user=owner,
        )
    assert "Insufficient stock" in str(exc_info.value)
    # Stock remains 200
    assert StockService.get_current_stock(item.id) == 200

    # Attempt to sell 1 box and 1 stick (201 sticks) -> must also be rejected
    with pytest.raises(exceptions.ValidationError) as exc_info:
        StockService.sell_cigarette(
            shop=shop,
            item=item,
            boxes=1,
            packs=0,
            sticks=1,
            user=owner,
        )
    assert "Insufficient stock" in str(exc_info.value)
    assert StockService.get_current_stock(item.id) == 200


@pytest.mark.django_db
def test_changing_sticks_per_pack_does_not_change_historical_ledger(shop_setup):
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = Item.objects.create(
        shop=shop,
        name='Four Square',
        category_name=ProductCategory.CIGARETTE,
        selling_price_paise=1000,
        cost_price_paise=800,
        sticks_per_pack=20,
        packs_per_box=10,
    )

    p_entry = StockService.record_cigarette_purchase(
        shop=shop, item=item, boxes=3, packs=0, sticks=0, user=owner
    )
    s_entry = StockService.sell_cigarette(
        shop=shop, item=item, boxes=0, packs=0, sticks=25, user=owner
    )

    p_id = p_entry.id
    s_id = s_entry.id

    # Owner changes sticks_per_pack and packs_per_box
    item.sticks_per_pack = 10
    item.packs_per_box = 5
    item.save()

    # Historical ledger entries must remain exactly the same
    historical_p = StockLedgerEntry.objects.get(id=p_id)
    historical_s = StockLedgerEntry.objects.get(id=s_id)
    assert historical_p.quantity_delta == 600
    assert historical_s.quantity_delta == -25
    assert StockService.get_current_stock(item.id) == 575


@pytest.mark.django_db
def test_cigarette_low_stock_alert(shop_setup):
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = Item.objects.create(
        shop=shop,
        name='Marlboro Red',
        category_name=ProductCategory.CIGARETTE,
        selling_price_paise=2000,
        cost_price_paise=1700,
        sticks_per_pack=20,
        packs_per_box=10,
        low_stock_threshold_boxes=2,  # threshold = 2 * 200 = 400 sticks
    )

    # Add 2 boxes (400 sticks) -> exactly at threshold
    StockService.record_cigarette_purchase(
        shop=shop, item=item, boxes=2, packs=0, sticks=0, user=owner
    )
    assert StockService.get_current_stock(item.id) == 400
    # 400 < 400 is False (not strictly below)
    assert item.is_low_stock_cigarette(400) is False

    # Sell 1 stick -> 399 sticks (below 2 boxes threshold)
    StockService.sell_cigarette(
        shop=shop, item=item, boxes=0, packs=0, sticks=1, user=owner
    )
    assert StockService.get_current_stock(item.id) == 399
    assert item.is_low_stock_cigarette(399) is True

    # Check that InventoryReportService detects it
    low_stock = InventoryReportService.get_low_stock_items(shop.id)
    item_alerts = [alert for alert in low_stock if alert['id'] == str(item.id)]
    assert len(item_alerts) == 1
    alert = item_alerts[0]
    assert alert['current_stock'] == 399
    assert alert['low_stock_threshold_boxes'] == 2
    assert alert['stick_breakdown']['display'] == "1 box, 9 pack, 19 stick"


@pytest.mark.django_db
def test_cigarette_purchase_and_sale_api(shop_setup):
    shop = shop_setup['shop']
    client = shop_setup['client']
    item = Item.objects.create(
        shop=shop,
        name='Wills Flake',
        category_name=ProductCategory.CIGARETTE,
        selling_price_paise=1000,
        cost_price_paise=800,
        sticks_per_pack=20,
        packs_per_box=10,
    )

    # API purchase: 3 boxes
    url_purchase = f'/api/inventory/items/{item.id}/cigarette-purchase/'
    resp_purchase = client.post(url_purchase, {'boxes': 3, 'packs': 0, 'sticks': 0}, format='json')
    assert resp_purchase.status_code == 201
    assert resp_purchase.data['current_stock'] == 600

    # API sale: 25 sticks
    url_sale = f'/api/inventory/items/{item.id}/cigarette-sale/'
    resp_sale = client.post(url_sale, {'boxes': 0, 'packs': 0, 'sticks': 25}, format='json')
    assert resp_sale.status_code == 200
    assert resp_sale.data['current_stock'] == 575
    assert resp_sale.data['stick_breakdown']['display'] == "2 box, 8 pack, 15 stick"

    # API item detail includes stick_breakdown
    resp_detail = client.get(f'/api/inventory/items/{item.id}/')
    assert resp_detail.status_code == 200
    assert resp_detail.data['sticks_per_pack'] == 20
    assert resp_detail.data['packs_per_box'] == 10
    assert resp_detail.data['stick_breakdown']['total_sticks'] == 575
