"""
Phase 11 — POS Operations & Bill Lifecycle Tests
Covers POS-01 through POS-04.
"""
from datetime import timedelta
import pytest
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from shops.models import Shop, ShopMember, Role
from inventory.models import Category, Item, StockLedgerEntry, StockMovementReason
from inventory.services import StockService
from billing.models import Bill, BillItem, HeldBill, PaymentMode, BillStatus
from ledgers.models import Customer, CustomerLedgerEntry, CustomerEntryType
from audit.models import AuditLogEntry, AuditAction

User = get_user_model()


@pytest.fixture
def pos_setup():
    owner = User.objects.create(phone='+919000011001')
    cashier = User.objects.create(phone='+919000011002')
    shop = Shop.objects.create(
        name="Chai & Cigarettes Corner",
        prefix="CCC01",
        owner=owner,
        owner_pin="1234",
        max_cashier_discount_percent=10,
        max_cashier_discount_paise=5000  # ₹50 max flat discount
    )
    ShopMember.objects.create(shop=shop, user=cashier, role=Role.CASHIER)

    cat = Category.objects.create(shop=shop, name="Cigarette")
    item1 = Item.objects.create(
        shop=shop,
        category=cat,
        name="Gold Flake Kings",
        selling_price_paise=1800,
        cost_price_paise=1500
    )
    # Give initial stock of 100
    StockService.record_movement(
        shop=shop,
        item=item1,
        delta=100,
        reason=StockMovementReason.INITIAL_STOCK,
        user=owner
    )

    customer = Customer.objects.create(
        shop=shop,
        name="Ramesh Sharma",
        phone="+919876543210"
    )

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)

    cashier_client = APIClient()
    cashier_client.force_authenticate(user=cashier)

    return {
        'owner': owner,
        'cashier': cashier,
        'shop': shop,
        'item1': item1,
        'customer': customer,
        'owner_client': owner_client,
        'cashier_client': cashier_client
    }


# ---------------------------------------------------------------------------
# 1. POS-01: Hold Bill & Resume Lifecycle
# ---------------------------------------------------------------------------
@pytest.mark.django_db
def test_hold_bill_and_resume_lifecycle(pos_setup):
    client = pos_setup['cashier_client']
    shop = pos_setup['shop']
    item1 = pos_setup['item1']

    stock_before = StockService.get_current_stock(item1.id)
    assert stock_before == 100

    # Hold an unfinished cart
    cart_data = [
        {'item_id': str(item1.id), 'name': item1.name, 'quantity': 5, 'unit_price_paise': 1800}
    ]
    resp = client.post(
        f"/api/billing/held-bills/?shop_id={shop.id}",
        {
            'label': 'Table 4',
            'device_id': 'COUNTER1',
            'cart_data': cart_data,
            'notes': 'Waiting for cold drinks'
        },
        format='json'
    )
    assert resp.status_code == 201
    held_id = resp.data['id']
    assert resp.data['label'] == 'Table 4'

    # POS-01: Stock MUST NOT be decremented while held
    stock_after_hold = StockService.get_current_stock(item1.id)
    assert stock_after_hold == 100

    # Verify Audit log for BILL_HELD
    assert AuditLogEntry.objects.filter(shop=shop, action=AuditAction.BILL_HELD).exists()

    # List held bills
    list_resp = client.get(f"/api/billing/held-bills/?shop_id={shop.id}")
    assert list_resp.status_code == 200
    assert len(list_resp.data) >= 1

    # Resume the held bill
    resume_resp = client.post(f"/api/billing/held-bills/{held_id}/resume/?shop_id={shop.id}")
    assert resume_resp.status_code == 200
    assert resume_resp.data['label'] == 'Table 4'
    assert len(resume_resp.data['cart_data']) == 1

    # Record should be deleted from held_bills
    assert not HeldBill.objects.filter(id=held_id).exists()

    # Verify Audit log for BILL_RESUMED
    assert AuditLogEntry.objects.filter(shop=shop, action=AuditAction.BILL_RESUMED).exists()


# ---------------------------------------------------------------------------
# 2. POS-02: Line-Item Discounts & Cashier Caps
# ---------------------------------------------------------------------------
@pytest.mark.django_db
def test_line_item_discounts_and_cashier_cap(pos_setup):
    cashier_client = pos_setup['cashier_client']
    owner_client = pos_setup['owner_client']
    shop = pos_setup['shop']
    item1 = pos_setup['item1']

    # 1. Cashier within limit (10% discount: 10% of 1800 = 180 paise)
    bill_data = {
        'payment_mode': PaymentMode.CASH,
        'items': [{
            'item_id': str(item1.id),
            'quantity': 2,
            'unit_price_paise': 1800,
            'discount_percent': 10.0,
            'discount_reason': 'Friendly discount'
        }]
    }
    resp = cashier_client.post(f"/api/billing/bills/?shop_id={shop.id}", bill_data, format='json')
    assert resp.status_code == 201
    bill_id = resp.data['id']
    bill = Bill.objects.get(id=bill_id)
    line_item = bill.items.first()
    assert line_item.discount_percent == 10.0
    # Gross = 3600, discount = 360, subtotal = 3240
    assert line_item.discount_paise == 360
    assert line_item.subtotal_paise == 3240
    assert bill.final_amount_paise == 3240

    # Verify DISCOUNT_APPLIED audit log exists
    assert AuditLogEntry.objects.filter(shop=shop, action=AuditAction.DISCOUNT_APPLIED).exists()

    # 2. Cashier exceeds limit (25% > 10% max) without owner PIN -> Rejected 403
    excessive_bill = {
        'payment_mode': PaymentMode.CASH,
        'items': [{
            'item_id': str(item1.id),
            'quantity': 1,
            'unit_price_paise': 1800,
            'discount_percent': 25.0,
            'discount_reason': 'Heavy discount'
        }]
    }
    rej_resp = cashier_client.post(f"/api/billing/bills/?shop_id={shop.id}", excessive_bill, format='json')
    assert rej_resp.status_code == 403
    assert "Owner PIN required" in str(rej_resp.data)

    # 3. Cashier exceeds limit with valid owner PIN ("1234") -> Accepted 201
    excessive_bill['owner_pin'] = '1234'
    ok_resp = cashier_client.post(f"/api/billing/bills/?shop_id={shop.id}", excessive_bill, format='json')
    assert ok_resp.status_code == 201

    # 4. Owner creates bill with any discount -> Always allowed without PIN prompt
    owner_bill = {
        'payment_mode': PaymentMode.CASH,
        'items': [{
            'item_id': str(item1.id),
            'quantity': 1,
            'unit_price_paise': 1800,
            'discount_percent': 50.0
        }]
    }
    owner_resp = owner_client.post(f"/api/billing/bills/?shop_id={shop.id}", owner_bill, format='json')
    assert owner_resp.status_code == 201


# ---------------------------------------------------------------------------
# 3. POS-03: Same-Day Bill Cancellation Flow with Stock & Udhaar Reversal
# ---------------------------------------------------------------------------
@pytest.mark.django_db
def test_same_day_bill_cancellation_flow(pos_setup):
    client = pos_setup['owner_client']
    shop = pos_setup['shop']
    item1 = pos_setup['item1']
    customer = pos_setup['customer']

    # Initial stock is 100
    assert StockService.get_current_stock(item1.id) == 100

    # Create bill with Udhaar for 5 units = ₹90.00
    create_resp = client.post(
        f"/api/billing/bills/?shop_id={shop.id}",
        {
            'payment_mode': PaymentMode.UDHAAR,
            'customer_id': str(customer.id),
            'items': [{'item_id': str(item1.id), 'quantity': 5, 'unit_price_paise': 1800}]
        },
        format='json'
    )
    assert create_resp.status_code == 201
    bill_id = create_resp.data['id']

    # Stock is now 95
    assert StockService.get_current_stock(item1.id) == 95

    # Customer has 9000 paise udhaar
    cust_balance = customer.ledger_entries.filter(
        entry_type=CustomerEntryType.CREDIT_GIVEN
    ).first().amount_paise
    assert cust_balance == 9000

    # Cancel bill on same day with valid PIN and reason
    cancel_resp = client.post(
        f"/api/billing/bills/{bill_id}/cancel/?shop_id={shop.id}",
        {
            'owner_pin': '1234',
            'reason': 'Customer returned goods right away'
        },
        format='json'
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.data['status'] == BillStatus.CANCELLED

    # POS-03: Stock MUST be restored (+5)
    assert StockService.get_current_stock(item1.id) == 100

    # POS-03: Customer udhaar balance MUST be reversed
    reversal_entry = customer.ledger_entries.filter(
        entry_type=CustomerEntryType.PAYMENT_RECEIVED
    ).first()
    assert reversal_entry is not None
    assert reversal_entry.amount_paise == 9000

    # Audit log entry for BILL_CANCELLED
    assert AuditLogEntry.objects.filter(shop=shop, action=AuditAction.BILL_CANCELLED).exists()


# ---------------------------------------------------------------------------
# 4. POS-03: Cancellation Rejected for Past Days or Wrong PIN
# ---------------------------------------------------------------------------
@pytest.mark.django_db
def test_bill_cancellation_rejected_past_days(pos_setup):
    client = pos_setup['owner_client']
    shop = pos_setup['shop']
    item1 = pos_setup['item1']

    # Create bill
    create_resp = client.post(
        f"/api/billing/bills/?shop_id={shop.id}",
        {
            'payment_mode': PaymentMode.CASH,
            'items': [{'item_id': str(item1.id), 'quantity': 1, 'unit_price_paise': 1800}]
        },
        format='json'
    )
    bill_id = create_resp.data['id']
    bill = Bill.objects.get(id=bill_id)

    # Set created_at to yesterday
    yesterday = timezone.now() - timedelta(days=1)
    Bill.objects.filter(id=bill_id).update(created_at=yesterday)

    # Attempt same-day cancel -> Rejected 400
    cancel_resp = client.post(
        f"/api/billing/bills/{bill_id}/cancel/?shop_id={shop.id}",
        {'owner_pin': '1234', 'reason': 'Late return'},
        format='json'
    )
    assert cancel_resp.status_code == 400
    assert "same calendar day" in str(cancel_resp.data)


@pytest.mark.django_db
def test_bill_cancellation_rejected_with_invalid_pin(pos_setup):
    client = pos_setup['owner_client']
    shop = pos_setup['shop']
    item1 = pos_setup['item1']

    create_resp = client.post(
        f"/api/billing/bills/?shop_id={shop.id}",
        {
            'payment_mode': PaymentMode.CASH,
            'items': [{'item_id': str(item1.id), 'quantity': 1, 'unit_price_paise': 1800}]
        },
        format='json'
    )
    bill_id = create_resp.data['id']

    # Attempt cancel with wrong PIN
    cancel_resp = client.post(
        f"/api/billing/bills/{bill_id}/cancel/?shop_id={shop.id}",
        {'owner_pin': '9999', 'reason': 'Customer returned'},
        format='json'
    )
    assert cancel_resp.status_code == 403
    assert "Invalid owner PIN" in str(cancel_resp.data)


# ---------------------------------------------------------------------------
# 5. POS-04: Reprint & WhatsApp Resend with Audit Logging
# ---------------------------------------------------------------------------
@pytest.mark.django_db
def test_bill_reprint_and_resend_audit(pos_setup):
    client = pos_setup['cashier_client']
    shop = pos_setup['shop']
    item1 = pos_setup['item1']
    customer = pos_setup['customer']

    create_resp = client.post(
        f"/api/billing/bills/?shop_id={shop.id}",
        {
            'payment_mode': PaymentMode.CASH,
            'customer_id': str(customer.id),
            'items': [{'item_id': str(item1.id), 'quantity': 1, 'unit_price_paise': 1800}]
        },
        format='json'
    )
    bill_id = create_resp.data['id']

    # 1. Reprint
    reprint_resp = client.post(f"/api/billing/bills/{bill_id}/reprint/?shop_id={shop.id}")
    assert reprint_resp.status_code == 200
    assert reprint_resp.data['reprint_count'] == 1
    assert AuditLogEntry.objects.filter(shop=shop, action=AuditAction.BILL_REPRINTED).exists()

    # 2. Resend WhatsApp
    resend_resp = client.post(f"/api/billing/bills/{bill_id}/resend-whatsapp/?shop_id={shop.id}")
    assert resend_resp.status_code == 200
    assert resend_resp.data['resend_count'] == 1
    assert 'whatsapp_url' in resend_resp.data
    assert 'wa.me/919876543210' in resend_resp.data['whatsapp_url']
    assert AuditLogEntry.objects.filter(shop=shop, action=AuditAction.BILL_RESENT).exists()
