import pytest
from datetime import date, timedelta
from django.utils import timezone
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from decimal import Decimal

from shops.models import Shop, ShopMember, Role
from inventory.models import Category, Item, StockMovementReason, ProductPriceHistory
from inventory.services import StockService
from billing.models import Bill, BillItem, BillStatus, PaymentMode, HeldBill
from billing.services import BillingService, CreditNoteService
from ledgers.models import Customer
from cashbook.models import Expense, ExpenseCategory, ExpensePaymentMode, CashBookDay
from audit.models import AuditLogEntry, AuditAction
from reports.services import ReportCalculationService
from sync.models import SyncOperation
from sync.engine import SyncEngineService

User = get_user_model()


@pytest.fixture
def test_setup(db):
    owner = User.objects.create(phone='+919876543210')
    shop = Shop.objects.create(
        name="Test Paan Corner",
        prefix="TPC",
        owner=owner,
        owner_pin="1234",
        max_cashier_discount_percent=10
    )
    cashier = User.objects.create(phone='+919876543211')
    ShopMember.objects.create(shop=shop, user=cashier, role=Role.CASHIER)

    category = Category.objects.create(shop=shop, name="Smokes")
    item = Item.objects.create(
        shop=shop,
        category=category,
        name="Classic Regular",
        selling_price_paise=1800,  # ₹18.00
        cost_price_paise=1500      # ₹15.00
    )
    StockService.record_movement(
        shop=shop,
        item=item,
        delta=10,
        reason=StockMovementReason.INITIAL_STOCK,
        user=owner
    )

    client = APIClient()
    client.force_authenticate(user=owner)
    return {
        'owner': owner,
        'cashier': cashier,
        'shop': shop,
        'item': item,
        'client': client
    }


@pytest.mark.django_db
def test_duplicate_phone_handling_and_auto_open(test_setup):
    """
    PHON-03: Entering an existing phone number auto-returns the existing customer instead of duplicating.
    """
    client = test_setup['client']
    shop = test_setup['shop']

    # Create initial customer
    resp1 = client.post(f'/api/ledgers/customers/?shop_id={shop.id}', {
        'name': 'Rahul Sharma',
        'phone': '9876511111',
        'credit_limit_paise': 50000
    }, format='json')
    assert resp1.status_code in [200, 201]
    cust_id = resp1.data['id']

    # Try creating with duplicate phone (should resolve to existing customer)
    resp2 = client.post(f'/api/ledgers/customers/?shop_id={shop.id}', {
        'name': 'Rahul Different Name',
        'phone': '9876511111',
        'credit_limit_paise': 100000
    }, format='json')
    assert resp2.status_code in [200, 201]
    assert resp2.data['id'] == cust_id
    assert Customer.objects.filter(shop=shop, phone='+919876511111').count() == 1


@pytest.mark.django_db
def test_phone_validation_rules(test_setup):
    """
    PHON-02: Rejects phone numbers that are not exactly 10 digits or start with digits 0-5.
    """
    client = test_setup['client']
    shop = test_setup['shop']

    invalid_phones = ['1234567890', '98765', '5987654321', '0987654321', '9876543210123']
    for bad_phone in invalid_phones:
        resp = client.post(f'/api/ledgers/customers/?shop_id={shop.id}', {
            'name': 'Invalid Tester',
            'phone': bad_phone
        }, format='json')
        assert resp.status_code == 400


@pytest.mark.django_db
def test_substring_and_last_4_phone_search(test_setup):
    """
    PHON-04: Fast customer search by full phone, last 4 digits, or name.
    """
    client = test_setup['client']
    shop = test_setup['shop']

    Customer.objects.create(
        shop=shop,
        name="Vikram Singh",
        phone="+919876549988",
        credit_limit_paise=50000
    )

    # Search by last 4 digits
    resp = client.get(f'/api/ledgers/customers/?shop_id={shop.id}&search=9988')
    assert resp.status_code == 200
    results = resp.data.get('results', resp.data) if isinstance(resp.data, dict) else resp.data
    assert any(c['phone'] == '+919876549988' for c in results)

    # Search by name substring
    resp_name = client.get(f'/api/ledgers/customers/?shop_id={shop.id}&search=Vikram')
    assert resp_name.status_code == 200
    results_name = resp_name.data.get('results', resp_name.data) if isinstance(resp_name.data, dict) else resp_name.data
    assert any(c['name'] == 'Vikram Singh' for c in results_name)


@pytest.mark.django_db
def test_price_history_and_audit_immutability(test_setup):
    """
    PROD-05 & AUDT-05: Price updates record history & audit trail; past bills retain historical price;
    audit logs cannot be edited or deleted.
    """
    client = test_setup['client']
    shop = test_setup['shop']
    item = test_setup['item']

    # 1. Create a bill at original price ₹18.00 (1800 paise)
    bill = Bill.objects.create(
        shop=shop,
        bill_number="BILL-HIST-001",
        device_id="DEV01",
        local_sequence=1,
        total_amount_paise=1800,
        final_amount_paise=1800,
        payment_mode=PaymentMode.CASH,
        status=BillStatus.COMPLETED
    )
    BillItem.objects.create(
        bill=bill,
        item=item,
        item_name=item.name,
        quantity=1,
        unit_price_paise=1800,
        subtotal_paise=1800
    )

    # 2. Update price to ₹20.00 (2000 paise)
    resp = client.patch(f'/api/inventory/items/{item.id}/?shop_id={shop.id}', {
        'selling_price_paise': 2000,
        'price_change_note': 'GST rate adjustment'
    }, format='json')
    assert resp.status_code == 200

    # 3. Verify ProductPriceHistory and AuditLogEntry
    assert ProductPriceHistory.objects.filter(item=item, new_price_paise=2000).exists()
    audit_entry = AuditLogEntry.objects.filter(
        shop=shop,
        action=AuditAction.PRICE_CHANGED,
        record_id=str(item.id)
    ).first()
    assert audit_entry is not None
    assert audit_entry.new_values['selling_price_paise'] == 2000

    # 4. Verify original bill item retained historical price (1800 paise)
    historical_item = BillItem.objects.get(bill=bill)
    assert historical_item.unit_price_paise == 1800

    # 5. Verify AuditLogEntry cannot be edited or deleted
    with pytest.raises(ValueError, match="AuditLogEntry is immutable and cannot be updated"):
        audit_entry.notes = "Tampered notes"
        audit_entry.save()

    with pytest.raises(ValueError, match="AuditLogEntry is immutable and cannot be deleted"):
        audit_entry.delete()


@pytest.mark.django_db
def test_returns_and_cancels_lifecycle(test_setup):
    """
    RETN-01 & POS-03: Credit note restores stock without mutating original bill;
    cancellation reverses stock & cash drawer with owner PIN check.
    """
    owner = test_setup['owner']
    shop = test_setup['shop']
    item = test_setup['item']
    initial_stock = StockService.get_current_stock(item.id)  # 10

    # Bill 1: Sold 2 units
    bill1 = Bill.objects.create(
        shop=shop,
        bill_number="BILL-RETN-001",
        device_id="DEV01",
        local_sequence=1,
        total_amount_paise=3600,
        final_amount_paise=3600,
        payment_mode=PaymentMode.CASH,
        status=BillStatus.COMPLETED
    )
    b_item1 = BillItem.objects.create(
        bill=bill1,
        item=item,
        item_name=item.name,
        quantity=2,
        unit_price_paise=1800,
        subtotal_paise=3600
    )
    StockService.record_movement(
        shop=shop,
        item=item,
        delta=-2,
        reason=StockMovementReason.SALE,
        user=owner
    )

    # Process return of 1 unit via CreditNoteService
    cn = CreditNoteService.create_credit_note(
        shop=shop,
        original_bill_id=bill1.id,
        items_data=[{'bill_item_id': str(b_item1.id), 'quantity': 1}],
        refund_mode='CASH',
        reason='Defective seal',
        user=owner
    )
    assert cn.total_amount_paise == 1800
    assert StockService.get_current_stock(item.id) == initial_stock - 1  # 9 units restored by 1

    # Original bill remains COMPLETED and intact
    bill1.refresh_from_db()
    assert bill1.status == BillStatus.COMPLETED
    assert bill1.final_amount_paise == 3600

    # Bill 2: Cancelled same-day with Owner PIN
    bill2 = Bill.objects.create(
        shop=shop,
        bill_number="BILL-CANC-002",
        device_id="DEV01",
        local_sequence=2,
        total_amount_paise=1800,
        final_amount_paise=1800,
        payment_mode=PaymentMode.CASH,
        status=BillStatus.COMPLETED
    )
    BillItem.objects.create(
        bill=bill2,
        item=item,
        item_name=item.name,
        quantity=1,
        unit_price_paise=1800,
        subtotal_paise=1800
    )
    StockService.record_movement(
        shop=shop,
        item=item,
        delta=-1,
        reason=StockMovementReason.SALE,
        user=owner
    )

    # Cancel bill
    cancelled = BillingService.cancel_bill_atomic(
        shop=shop,
        bill_id=bill2.id,
        user=owner,
        owner_pin="1234",
        reason="Customer walked away without paying"
    )
    assert cancelled.status == BillStatus.CANCELLED
    assert StockService.get_current_stock(item.id) == initial_stock - 1  # restored back


@pytest.mark.django_db
def test_concurrent_offline_sales_stock_conflict(test_setup):
    """
    SYNC-11: Concurrent offline sales of last inventory unit persist both bills;
    second bill flagged with has_stock_conflict=True and logs STOCK_CONFLICT.
    """
    shop = test_setup['shop']
    item = test_setup['item']
    # Reset item stock to exactly 1 unit
    current_qty = StockService.get_current_stock(item.id)
    StockService.record_movement(
        shop=shop,
        item=item,
        delta=1 - current_qty,
        reason=StockMovementReason.ADJUSTMENT_COUNT,
        user=test_setup['owner']
    )
    assert StockService.get_current_stock(item.id) == 1

    import uuid
    # Device A syncs bill for 1 unit
    bill_id_a = str(uuid.uuid4())
    SyncEngineService.process_batch(
        shop=shop,
        device_id="DEV_A",
        operations=[{
            'idempotency_key': f'op_{bill_id_a}',
            'entity_type': 'bill',
            'action': 'CREATE',
            'entity_id': bill_id_a,
            'data': {
                'bill_number': 'OFFLINE-A-001',
                'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 1800}],
                'payment_mode': 'CASH',
                'cash_amount_paise': 1800,
            }
        }],
        user=test_setup['owner']
    )
    assert StockService.get_current_stock(item.id) == 0

    # Device B syncs concurrent bill for 1 unit of now exhausted stock
    bill_id_b = str(uuid.uuid4())
    SyncEngineService.process_batch(
        shop=shop,
        device_id="DEV_B",
        operations=[{
            'idempotency_key': f'op_{bill_id_b}',
            'entity_type': 'bill',
            'action': 'CREATE',
            'entity_id': bill_id_b,
            'data': {
                'bill_number': 'OFFLINE-B-002',
                'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 1800}],
                'payment_mode': 'CASH',
                'cash_amount_paise': 1800,
            }
        }],
        user=test_setup['owner']
    )

    # Both bills exist (zero bill loss non-negotiable)
    bill_a = Bill.objects.get(bill_number='OFFLINE-A-001')
    bill_b = Bill.objects.get(bill_number='OFFLINE-B-002')
    assert bill_a.has_stock_conflict is False
    assert bill_b.has_stock_conflict is True
    assert AuditLogEntry.objects.filter(
        shop=shop,
        action=AuditAction.STOCK_CONFLICT,
        record_id=str(bill_b.id)
    ).exists()


@pytest.mark.django_db
def test_hold_and_resume_bill_idempotency(test_setup):
    """
    POS-01: Park bill with table/customer name and resume without cart loss.
    """
    client = test_setup['client']
    shop = test_setup['shop']
    item = test_setup['item']

    # Hold bill
    cart_data = [
        {'item_id': str(item.id), 'name': item.name, 'quantity': 3, 'unit_price_paise': 1800}
    ]
    resp = client.post(f'/api/billing/held-bills/?shop_id={shop.id}', {
        'label': 'Table 4 Chotu',
        'cart_data': cart_data,
        'notes': 'Waiting for cold drink'
    }, format='json')
    assert resp.status_code == 201
    held_id = resp.data['id']

    # Resume bill
    resp_resume = client.post(f'/api/billing/held-bills/{held_id}/resume/?shop_id={shop.id}')
    assert resp_resume.status_code == 200
    assert resp_resume.data['label'] == 'Table 4 Chotu'
    assert len(resp_resume.data['cart_data']) == 1
    assert resp_resume.data['cart_data'][0]['quantity'] == 3


@pytest.mark.django_db
def test_expenses_deduct_from_gross_profit_pl_report(test_setup):
    """
    EXPN-01: Expenses recorded with category, amount, date, and payment mode feed P&L net profit report.
    """
    client = test_setup['client']
    shop = test_setup['shop']
    item = test_setup['item']
    today = timezone.now().date()

    # 1. Complete a sale: 2 units sold for ₹36 (COGS ₹30, Gross Profit ₹6)
    bill = Bill.objects.create(
        shop=shop,
        bill_number="BILL-EXPN-001",
        device_id="DEV01",
        local_sequence=1,
        total_amount_paise=3600,
        final_amount_paise=3600,
        payment_mode=PaymentMode.CASH,
        status=BillStatus.COMPLETED
    )
    BillItem.objects.create(
        bill=bill,
        item=item,
        item_name=item.name,
        quantity=2,
        unit_price_paise=1800,
        subtotal_paise=3600
    )

    # 2. Record operational expense via API: ₹2.00 (200 paise) Tea & Snacks
    resp = client.post(f'/api/cashbook/expenses/?shop_id={shop.id}', {
        'category': ExpenseCategory.TEA_SNACKS,
        'amount_paise': 200,
        'date': str(today),
        'payment_mode': ExpensePaymentMode.CASH,
        'notes': 'Chai for staff'
    }, format='json')
    assert resp.status_code == 201

    # 3. Verify P&L report calculations
    summary = ReportCalculationService.get_sales_profit_summary(shop, date_from=today, date_to=today)
    assert summary['total_sales_paise'] == 3600
    assert summary['total_cost_paise'] == 3000
    assert summary['gross_profit_paise'] == 600
    assert summary['total_expenses_paise'] == 200
    assert summary['net_profit_paise'] == 400  # 600 - 200 = 400 paise (₹4.00)
    assert summary['formatted_net_profit'] == "₹4.00"
