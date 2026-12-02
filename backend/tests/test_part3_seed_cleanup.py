from io import StringIO
import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from accounts.models import User
from audit.models import AuditLogEntry
from billing.models import Bill, BillItem, PaymentMode
from inventory.models import Category, Item
from shops.models import Role, Shop, ShopMember


@pytest.fixture
def seed_cleanup_setup(db):
    owner = User.objects.create_user(phone='+919871112233', email='cleanup@example.com', full_name='Cleanup Owner')
    shop = Shop.objects.create(name='Cleanup Shop', prefix='CS', owner=owner)
    ShopMember.objects.create(shop=shop, user=owner, role=Role.OWNER)
    cat = Category.objects.create(shop=shop, name='Cigarette')

    # Seeded item WITH sales history
    sold_item = Item.objects.create(
        shop=shop,
        category=cat,
        category_name='Cigarette',
        name='Gold Flake Kings',
        selling_price_paise=1800,
        cost_price_paise=1500,
    )
    bill = Bill.objects.create(
        shop=shop,
        bill_number='CS-0001',
        local_sequence=1,
        payment_mode=PaymentMode.CASH,
        total_amount_paise=1800,
        final_amount_paise=1800,
        cash_amount_paise=1800,
        created_by=owner,
    )
    BillItem.objects.create(
        bill=bill,
        item=sold_item,
        item_name=sold_item.name,
        quantity=1,
        unit_price_paise=1800,
        subtotal_paise=1800,
    )

    # Seeded item WITH NO history
    unused_item = Item.objects.create(
        shop=shop,
        category=cat,
        category_name='Cigarette',
        name='Marlboro Lights',
        selling_price_paise=2000,
        cost_price_paise=1700,
    )

    return {
        'owner': owner,
        'shop': shop,
        'sold_item': sold_item,
        'unused_item': unused_item,
        'bill': bill,
    }


@pytest.mark.django_db
def test_dry_run_prints_count_and_deletes_nothing(seed_cleanup_setup):
    out = StringIO()
    call_command('cleanup_seeded_products', '--dry-run', stdout=out)
    output = out.getvalue()

    assert 'Would delete 1 seeded product(s)' in output
    assert 'deactivate 1 seeded product(s)' in output
    assert Item.all_objects.filter(id=seed_cleanup_setup['unused_item'].id).exists()
    assert Item.all_objects.get(id=seed_cleanup_setup['sold_item'].id).is_active is True
    assert AuditLogEntry.objects.filter(notes='seed cleanup').count() == 0


@pytest.mark.django_db
def test_cleanup_deactivates_sold_item_deletes_unused_and_is_idempotent(seed_cleanup_setup):
    owner = seed_cleanup_setup['owner']
    shop = seed_cleanup_setup['shop']
    sold_item = seed_cleanup_setup['sold_item']
    unused_item = seed_cleanup_setup['unused_item']
    bill = seed_cleanup_setup['bill']

    # First run
    out1 = StringIO()
    call_command('cleanup_seeded_products', stdout=out1)
    assert 'deleted 1 product(s), deactivated 1 product(s)' in out1.getvalue()

    # Unused item hard-deleted
    assert not Item.all_objects.filter(id=unused_item.id).exists()

    # Sold item deactivated & marked seeded_legacy, NOT deleted
    sold_item.refresh_from_db()
    assert sold_item.is_active is False
    assert sold_item.seeded_legacy is True

    # Audit log entries recorded with reason "seed cleanup"
    logs = AuditLogEntry.objects.filter(shop=shop, notes='seed cleanup')
    assert logs.count() == 2

    # Hidden from setup / POS items listing, but bill reprint still works and shows item
    client = APIClient()
    client.force_authenticate(user=owner)
    r_items = client.get(f'/api/inventory/items/?shop_id={shop.id}')
    assert r_items.status_code == 200
    assert len(r_items.data) == 0

    r_reprint = client.post(f'/api/billing/bills/{bill.id}/reprint/?shop_id={shop.id}')
    assert r_reprint.status_code == 200
    r_bill = client.get(f'/api/billing/bills/{bill.id}/?shop_id={shop.id}')
    assert r_bill.status_code == 200
    assert r_bill.data['items'][0]['item_name'] == 'Gold Flake Kings'

    # Second run is idempotent: changes nothing
    out2 = StringIO()
    call_command('cleanup_seeded_products', stdout=out2)
    assert 'deleted 0 product(s), deactivated 0 product(s)' in out2.getvalue()
    assert AuditLogEntry.objects.filter(shop=shop, notes='seed cleanup').count() == 2
