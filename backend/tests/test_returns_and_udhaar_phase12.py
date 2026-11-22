"""
Phase 12: Returns, Credit Notes & Udhaar Allocation Tests
Tests: RETN-01, UDHR-01, UDHR-02
"""
import pytest
from django.contrib.auth import get_user_model
from billing.models import Bill, BillItem, CreditNote, BillStatus, PaymentMode, RefundMode
from billing.services import CreditNoteService, BillingService
from ledgers.models import Customer, CustomerLedgerEntry, CustomerEntryType
from ledgers.services import FifoAllocationService
from audit.models import AuditLogEntry, AuditAction
from inventory.models import Item, ItemVariant, StockMovementReason, StockLedgerEntry
from inventory.services import StockService
from shops.models import Shop, ShopMember

User = get_user_model()


@pytest.fixture
def shop_and_user(db):
    user = User.objects.create_user(phone='+919000000012', password='pw')
    shop = Shop.objects.create(name='TestShop12', prefix='TS12', owner=user, owner_pin='5678')
    return shop, user


@pytest.fixture
def item_with_stock(shop_and_user):
    shop, user = shop_and_user
    from inventory.models import Category
    cat, _ = Category.objects.get_or_create(shop=shop, name='Misc')
    item = Item.objects.create(shop=shop, name='Chips', category=cat, selling_price_paise=1000, cost_price_paise=700)
    StockService.record_movement(shop=shop, item=item, delta=100, reason=StockMovementReason.PURCHASE, reference_id='init', user=user)
    return item


@pytest.fixture
def completed_bill(shop_and_user, item_with_stock):
    shop, user = shop_and_user
    item = item_with_stock
    bill, _ = BillingService.create_bill_atomic(shop=shop, user=user, validated_data={
        'device_id': 'COUNTER1',
        'items': [{'item_id': str(item.id), 'quantity': 4}],
        'payment_mode': PaymentMode.CASH,
        'discount_paise': 0, 'tax_paise': 0,
        'cash_amount_paise': 4000, 'upi_amount_paise': 0, 'udhaar_amount_paise': 0,
    })
    return bill, item


@pytest.fixture
def customer(shop_and_user):
    shop, user = shop_and_user
    return Customer.objects.create(shop=shop, name='Ramesh', phone='+919111111111')


def _stock(item):
    return StockService.get_current_stock(item.id)


# RETN-01: Cash refund creates credit note, restores stock, leaves original bill intact
def test_cash_refund_creates_credit_note(shop_and_user, completed_bill):
    shop, user = shop_and_user
    bill, item = completed_bill
    stock_before = _stock(item)

    cn = CreditNoteService.create_credit_note(
        shop=shop,
        original_bill_id=bill.id,
        items_data=[{'bill_item_id': str(bill.items.first().id), 'quantity': 2}],
        refund_mode=RefundMode.CASH,
        reason='Customer changed mind',
        user=user
    )

    assert cn.credit_note_number.startswith('TS12-CN-')
    assert cn.total_amount_paise == 2000  # 2 × ₹10
    assert cn.refund_mode == RefundMode.CASH
    assert _stock(item) == stock_before + 2  # restored

    # Original bill unchanged
    bill.refresh_from_db()
    assert bill.status == BillStatus.COMPLETED
    assert bill.total_amount_paise == 4000


# RETN-01: Customer credit adjusts ledger, no ledger entry for cash refund
def test_customer_credit_adjusts_ledger(shop_and_user, completed_bill, customer):
    shop, user = shop_and_user
    bill, item = completed_bill
    bill.customer = customer
    bill.udhaar_amount_paise = 4000
    bill.save(update_fields=['customer', 'udhaar_amount_paise', 'updated_at'])

    CustomerLedgerEntry.objects.create(
        shop=shop, customer=customer, entry_type=CustomerEntryType.CREDIT_GIVEN,
        amount_paise=4000, reference_id=bill.bill_number, created_by=user
    )

    cn = CreditNoteService.create_credit_note(
        shop=shop,
        original_bill_id=bill.id,
        items_data=[{'bill_item_id': str(bill.items.first().id), 'quantity': 1}],
        refund_mode=RefundMode.CUSTOMER_CREDIT,
        reason='Wrong item',
        user=user
    )

    credit_note_entries = CustomerLedgerEntry.objects.filter(
        customer=customer, entry_type=CustomerEntryType.CREDIT_NOTE
    )
    assert credit_note_entries.count() == 1
    assert credit_note_entries.first().amount_paise == 1000  # 1 × ₹10

    # Cash refund should NOT create ledger entry
    cn_cash = CreditNoteService.create_credit_note(
        shop=shop,
        original_bill_id=bill.id,
        items_data=[{'bill_item_id': str(bill.items.first().id), 'quantity': 1}],
        refund_mode=RefundMode.CASH,
        reason='Refund cash',
        user=user
    )
    assert CustomerLedgerEntry.objects.filter(customer=customer, reference_id=cn_cash.credit_note_number).count() == 0


# RETN-01: Original bill immutability — model-level, no historical record modified
def test_original_bill_immutable(shop_and_user, completed_bill):
    shop, user = shop_and_user
    bill, item = completed_bill
    original_total = bill.total_amount_paise
    original_item_count = bill.items.count()

    CreditNoteService.create_credit_note(
        shop=shop,
        original_bill_id=bill.id,
        items_data=[{'bill_item_id': str(bill.items.first().id), 'quantity': 2}],
        refund_mode=RefundMode.CASH,
        reason='Test immutability',
        user=user
    )

    bill.refresh_from_db()
    assert bill.total_amount_paise == original_total
    assert bill.items.count() == original_item_count
    assert bill.status == BillStatus.COMPLETED


# UDHR-01: Udhaar limit blocks without PIN, allows with PIN and logs audit
@pytest.mark.django_db
def test_udhaar_credit_limit_enforcement(shop_and_user, item_with_stock, customer):
    from rest_framework.test import APIClient
    shop, user = shop_and_user
    item = item_with_stock
    customer.credit_limit_paise = 20000  # ₹200
    customer.save()

    client = APIClient()
    client.force_authenticate(user=user)

    # Attempt ₹250 udhaar without PIN → 403
    resp = client.post('/api/billing/bills/', {
        'device_id': 'COUNTER1',
        'items': [{'item_id': str(item.id), 'quantity': 25}],
        'payment_mode': 'UDHAAR',
        'customer_id': str(customer.id),
        'udhaar_amount_paise': 25000,
        'cash_amount_paise': 0,
        'upi_amount_paise': 0,
        'discount_paise': 0,
        'tax_paise': 0,
    }, format='json')
    assert resp.status_code == 403, f"Expected 403, got {resp.status_code}: {resp.data}"

    # Attempt same with valid owner PIN → 201
    resp2 = client.post('/api/billing/bills/', {
        'device_id': 'COUNTER1',
        'items': [{'item_id': str(item.id), 'quantity': 25}],
        'payment_mode': 'UDHAAR',
        'customer_id': str(customer.id),
        'udhaar_amount_paise': 25000,
        'cash_amount_paise': 0,
        'upi_amount_paise': 0,
        'discount_paise': 0,
        'tax_paise': 0,
        'owner_pin': '5678',
    }, format='json')
    assert resp2.status_code == 201, f"Expected 201, got {resp2.status_code}: {resp2.data}"

    # Audit log must have UDHAAR_LIMIT_OVERRIDDEN
    assert AuditLogEntry.objects.filter(action=AuditAction.UDHAAR_LIMIT_OVERRIDDEN).exists()


# UDHR-02: FIFO payment allocation across multiple bills
@pytest.mark.django_db
def test_fifo_payment_allocation(shop_and_user, item_with_stock, customer):
    shop, user = shop_and_user
    item = item_with_stock

    # Create 3 udhaar bills: ₹100, ₹150, ₹200
    for amount in [10000, 15000, 20000]:
        bill, _ = BillingService.create_bill_atomic(shop=shop, user=user, validated_data={
            'device_id': 'COUNTER1',
            'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': amount}],
            'payment_mode': PaymentMode.UDHAAR,
            'customer_id': str(customer.id),
            'udhaar_amount_paise': amount,
            'cash_amount_paise': 0, 'upi_amount_paise': 0,
            'discount_paise': 0, 'tax_paise': 0,
        })
        CustomerLedgerEntry.objects.create(
            shop=shop, customer=customer, entry_type=CustomerEntryType.CREDIT_GIVEN,
            amount_paise=amount, reference_id=bill.bill_number, created_by=user
        )

    # Payment of ₹180 → should clear ₹100 bill fully and ₹80 of ₹150 bill
    allocations = FifoAllocationService.calculate_fifo_allocations(customer, 18000)

    assert len(allocations) == 2
    assert allocations[0]['allocated_paise'] == 10000  # Bill 1 fully paid
    assert allocations[0]['bill_remaining_paise'] == 0
    assert allocations[1]['allocated_paise'] == 8000   # Bill 2 partially paid
    assert allocations[1]['bill_remaining_paise'] == 7000  # 15000 - 8000


# UDHR-02: get_customer_unpaid_bills returns correct status
@pytest.mark.django_db
def test_get_customer_unpaid_bills(shop_and_user, item_with_stock, customer):
    shop, user = shop_and_user
    item = item_with_stock

    bill, _ = BillingService.create_bill_atomic(shop=shop, user=user, validated_data={
        'device_id': 'COUNTER1',
        'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 10000}],
        'payment_mode': PaymentMode.UDHAAR,
        'customer_id': str(customer.id),
        'udhaar_amount_paise': 10000,
        'cash_amount_paise': 0, 'upi_amount_paise': 0,
        'discount_paise': 0, 'tax_paise': 0,
    })
    CustomerLedgerEntry.objects.create(
        shop=shop, customer=customer, entry_type=CustomerEntryType.CREDIT_GIVEN,
        amount_paise=10000, reference_id=bill.bill_number, created_by=user
    )

    bills = FifoAllocationService.get_customer_unpaid_bills(customer)
    assert len(bills) == 1
    assert bills[0]['status'] == 'UNPAID'
    assert bills[0]['remaining_paise'] == 10000

    # Record partial payment
    allocs = [{'bill_id': str(bill.id), 'bill_number': bill.bill_number, 'allocated_paise': 4000, 'bill_date': bill.created_at.date().isoformat(), 'bill_remaining_paise': 6000}]
    entry = CustomerLedgerEntry.objects.create(
        shop=shop, customer=customer, entry_type=CustomerEntryType.PAYMENT_RECEIVED,
        amount_paise=4000, created_by=user, allocations=allocs
    )

    bills = FifoAllocationService.get_customer_unpaid_bills(customer)
    assert bills[0]['status'] == 'PARTIAL'
    assert bills[0]['paid_paise'] == 4000
    assert bills[0]['remaining_paise'] == 6000
