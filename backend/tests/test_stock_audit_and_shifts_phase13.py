"""
Phase 13: Stock Audit, Shift Handover & Offline Stock Conflicts Tests
Requirements: STCK-06, STCK-07, SHFT-01, SYNC-11
"""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from shops.models import Shop, ShopMember, Role
from inventory.models import (
    Item, Category, StockMovementReason,
    StockAdjustmentRequest, StockAdjustmentStatus,
    PhysicalStockAudit, StockAuditStatus
)
from inventory.services import StockService, StockAdjustmentService, StockAuditService
from cashbook.models import ShiftHandover, ShiftHandoverStatus, CashBookDay
from cashbook.services import ShiftHandoverService
from billing.models import Bill, PaymentMode, BillStatus
from billing.services import BillingService
from sync.engine import SyncEngineService
from audit.models import AuditLogEntry, AuditAction

User = get_user_model()


@pytest.fixture
def shop_setup(db):
    owner = User.objects.create_user(phone='+919000000013', password='pw')
    cashier = User.objects.create_user(phone='+919000000014', password='pw')
    shop = Shop.objects.create(name='Phase13Shop', prefix='P13', owner=owner, owner_pin='1234')
    ShopMember.objects.create(shop=shop, user=cashier, role=Role.CASHIER)

    cat, _ = Category.objects.get_or_create(shop=shop, name='Groceries')
    item = Item.objects.create(
        shop=shop,
        category=cat,
        name='Maggi Noodles',
        selling_price_paise=1500,
        cost_price_paise=1000
    )
    # Give initial stock of 50 units
    StockService.record_movement(
        shop=shop,
        item=item,
        delta=50,
        reason=StockMovementReason.INITIAL_STOCK,
        user=owner
    )

    return {
        'shop': shop,
        'owner': owner,
        'cashier': cashier,
        'item': item,
    }


# STCK-06: Cashier stock adjustment queues as PENDING and requires owner approval
@pytest.mark.django_db
def test_cashier_stock_adjustment_requires_owner_approval(shop_setup):
    shop = shop_setup['shop']
    cashier = shop_setup['cashier']
    owner = shop_setup['owner']
    item = shop_setup['item']

    cashier_client = APIClient()
    cashier_client.force_authenticate(user=cashier)

    # 1. Cashier creates stock adjustment for damage (-5)
    resp = cashier_client.post('/api/inventory/stock-adjustments/', {
        'shop_id': str(shop.id),
        'item_id': str(item.id),
        'quantity_delta': -5,
        'reason': StockMovementReason.DAMAGE,
        'notes': '5 packets chewed by rats',
    }, format='json')

    assert resp.status_code == 201
    adj_id = resp.data['id']
    assert resp.data['status'] == StockAdjustmentStatus.PENDING

    # Stock should NOT have changed yet (still 50)
    assert StockService.get_current_stock(item.id) == 50

    # Cashier cannot approve
    resp_approve_cashier = cashier_client.post(f'/api/inventory/stock-adjustments/{adj_id}/approve/')
    assert resp_approve_cashier.status_code == 403

    # Owner approves
    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)
    resp_approve_owner = owner_client.post(f'/api/inventory/stock-adjustments/{adj_id}/approve/')
    assert resp_approve_owner.status_code == 200
    assert resp_approve_owner.data['status'] == StockAdjustmentStatus.APPROVED

    # Stock is now 45
    assert StockService.get_current_stock(item.id) == 45

    # Audit log entry created
    assert AuditLogEntry.objects.filter(
        shop=shop,
        action=AuditAction.STOCK_ADJUSTMENT_APPROVED,
        record_id=str(adj_id)
    ).exists()


# STCK-06: Owner stock adjustment is auto-approved immediately
@pytest.mark.django_db
def test_owner_stock_adjustment_auto_approved(shop_setup):
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = shop_setup['item']

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)

    resp = owner_client.post('/api/inventory/stock-adjustments/', {
        'shop_id': str(shop.id),
        'item_id': str(item.id),
        'quantity_delta': -2,
        'reason': StockMovementReason.THEFT,
        'notes': '2 packets missing from front display',
    }, format='json')

    assert resp.status_code == 201
    assert resp.data['status'] == StockAdjustmentStatus.APPROVED

    # Stock decrements immediately from 50 to 48
    assert StockService.get_current_stock(item.id) == 48


# STCK-07: Physical stock audit counts and owner approval variance reconciliation
@pytest.mark.django_db
def test_physical_stock_audit_variance_reconciliation(shop_setup):
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = shop_setup['item']

    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)

    # Physical count reveals 42 items (8 missing)
    resp = owner_client.post('/api/inventory/stock-audits/', {
        'shop_id': str(shop.id),
        'notes': 'End of month audit',
        'items': [
            {'item_id': str(item.id), 'counted_quantity': 42}
        ]
    }, format='json')

    assert resp.status_code == 201
    audit_id = resp.data['id']
    assert len(resp.data['items']) == 1
    assert resp.data['items'][0]['system_quantity'] == 50
    assert resp.data['items'][0]['counted_quantity'] == 42
    assert resp.data['items'][0]['variance_quantity'] == -8

    # Stock should still be 50 before approval
    assert StockService.get_current_stock(item.id) == 50

    # Approve audit
    resp_approve = owner_client.post(f'/api/inventory/stock-audits/{audit_id}/approve/')
    assert resp_approve.status_code == 200
    assert resp_approve.data['status'] == StockAuditStatus.APPROVED

    # Stock is now 42
    assert StockService.get_current_stock(item.id) == 42
    assert AuditLogEntry.objects.filter(
        shop=shop,
        action=AuditAction.STOCK_AUDIT_APPROVED,
        record_id=str(audit_id)
    ).exists()


# SHFT-01: Shift handover records closing and opening counts and flags discrepancies
@pytest.mark.django_db
def test_shift_handover_flags_discrepancy(shop_setup):
    shop = shop_setup['shop']
    cashier = shop_setup['cashier']
    owner = shop_setup['owner']

    # Closing cashier finishes shift
    cashier_client = APIClient()
    cashier_client.force_authenticate(user=cashier)

    resp_start = cashier_client.post('/api/cashbook/shift-handovers/', {
        'shop_id': str(shop.id),
        'closing_cash_paise': 45000,  # ₹450 counted
        'notes': 'Evening shift close',
    }, format='json')

    assert resp_start.status_code == 201
    handover_id = resp_start.data['id']
    assert resp_start.data['status'] == ShiftHandoverStatus.AWAITING_OPENING_COUNT

    # Incoming cashier takes over and counts ₹420 (₹30 discrepancy)
    owner_client = APIClient()
    owner_client.force_authenticate(user=owner)

    resp_complete = owner_client.post(f'/api/cashbook/shift-handovers/{handover_id}/complete/', {
        'opening_cash_paise': 42000,
    }, format='json')

    assert resp_complete.status_code == 200
    assert resp_complete.data['status'] == ShiftHandoverStatus.DISCREPANCY_FLAGGED
    assert resp_complete.data['handover_discrepancy_paise'] == -3000

    # Ensure discrepancy was logged in AuditLogEntry
    assert AuditLogEntry.objects.filter(
        shop=shop,
        action=AuditAction.SHIFT_HANDOVER,
        record_id=str(handover_id)
    ).exists()


# SYNC-11: Concurrent offline sales of last unit flags stock conflict without dropping bill
@pytest.mark.django_db
def test_concurrent_offline_sales_stock_conflict_flagged(shop_setup):
    import uuid
    shop = shop_setup['shop']
    owner = shop_setup['owner']
    item = shop_setup['item']

    # Set item stock down to exactly 1 unit
    current = StockService.get_current_stock(item.id)
    StockService.record_movement(shop=shop, item=item, delta=-(current - 1), reason=StockMovementReason.DAMAGE, user=owner)
    assert StockService.get_current_stock(item.id) == 1

    # Device 1 syncs offline bill selling 1 unit
    SyncEngineService.process_batch(
        shop=shop,
        device_id='DEV1',
        operations=[{
            'idempotency_key': 'offline_op_1',
            'entity_type': 'bill',
            'action': 'CREATE',
            'entity_id': str(uuid.uuid4()),
            'data': {
                'bill_number': 'P13-DEV1-000001',
                'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 1500}],
                'payment_mode': 'CASH',
                'cash_amount_paise': 1500,
            }
        }],
        user=owner
    )

    # First bill succeeded and stock is now 0
    bill1 = Bill.objects.get(bill_number='P13-DEV1-000001')
    assert bill1.has_stock_conflict is False
    assert StockService.get_current_stock(item.id) == 0

    # Device 2 concurrently sold the same unit offline and now syncs
    SyncEngineService.process_batch(
        shop=shop,
        device_id='DEV2',
        operations=[{
            'idempotency_key': 'offline_op_2',
            'entity_type': 'bill',
            'action': 'CREATE',
            'entity_id': str(uuid.uuid4()),
            'data': {
                'bill_number': 'P13-DEV2-000001',
                'items': [{'item_id': str(item.id), 'quantity': 1, 'unit_price_paise': 1500}],
                'payment_mode': 'CASH',
                'cash_amount_paise': 1500,
            }
        }],
        user=owner
    )

    # Second bill must NOT be dropped! It must exist in database
    bill2 = Bill.objects.get(bill_number='P13-DEV2-000001')
    assert bill2 is not None
    # Must be flagged as stock conflict
    assert bill2.has_stock_conflict is True

    # Audit log records the stock conflict
    assert AuditLogEntry.objects.filter(
        shop=shop,
        action=AuditAction.STOCK_CONFLICT,
        record_id=str(bill2.id)
    ).exists()
