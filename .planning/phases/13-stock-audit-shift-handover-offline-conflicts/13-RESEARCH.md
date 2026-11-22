# Phase 13 Research: Stock Audit, Shift Handover & Offline Conflicts

## Executive Summary
Phase 13 focuses on operational and inventory integrity:
1. **Stock Adjustment (`STCK-06`)**: Mandatory reasons (`DAMAGE`, `THEFT`, `ADJUSTMENT_COUNT`). Cashier adjustments queue as `PENDING` until approved by shop owner/manager; owner adjustments execute immediately.
2. **Physical Stock Count (`STCK-07`)**: Dedicated screen/workflow to input physical counted quantities, calculate variance (`counted - current`), and commit adjustments on owner approval.
3. **Shift Handover (`SHFT-01`)**: Closing cashier records physical cash, incoming cashier records cash count. Discrepancies are flagged and never auto-corrected.
4. **Offline Stock Conflicts (`SYNC-11`)**: When two offline devices sell the last unit concurrently, server accepts the first sale and flags the second as `has_stock_conflict = True` with an audit log entry; the bill is never dropped.

## Architecture & Design Decisions

### 1. Stock Adjustment Workflow (`STCK-06`)
- Model `StockAdjustmentRequest(ShopScopedModel)`:
  - `item = ForeignKey(Item)`
  - `variant = ForeignKey(ItemVariant, null=True, blank=True)`
  - `quantity_delta = IntegerField()`
  - `reason = CharField(choices=StockMovementReason.choices)` (restricted to `DAMAGE`, `THEFT`, `ADJUSTMENT_COUNT`)
  - `notes = TextField()` (mandatory)
  - `status = CharField(choices=['PENDING', 'APPROVED', 'REJECTED'], default='PENDING')`
  - `requested_by = ForeignKey(User)`
  - `reviewed_by = ForeignKey(User, null=True)`
  - `reviewed_at = DateTimeField(null=True)`
  - `rejection_reason = TextField(blank=True)`
- If requester has role `OWNER` or `MANAGER`, status immediately becomes `APPROVED` and `StockService.record_movement(...)` is called synchronously.
- If requester has role `CASHIER`, status remains `PENDING` until owner approves via `/api/inventory/stock-adjustments/{id}/approve/`.

### 2. Physical Stock Count Session (`STCK-07`)
- Model `PhysicalStockAudit(ShopScopedModel)` & `PhysicalStockAuditItem`:
  - `status = ['IN_PROGRESS', 'SUBMITTED', 'APPROVED', 'CANCELLED']`
  - Items record: `item`, `variant`, `system_quantity`, `counted_quantity`, `variance_quantity`.
  - When approved by owner, each item with `variance_quantity != 0` generates an approved `StockLedgerEntry` with reason `ADJUSTMENT_COUNT`.

### 3. Shift Handover Protocol (`SHFT-01`)
- Model `ShiftHandover(ShopScopedModel)`:
  - `closing_cashier = ForeignKey(User)`
  - `opening_cashier = ForeignKey(User, null=True)`
  - `expected_cash_paise = BigIntegerField()`
  - `closing_cash_paise = BigIntegerField()`
  - `opening_cash_paise = BigIntegerField(null=True)`
  - `closing_discrepancy_paise = BigIntegerField(default=0)`
  - `handover_discrepancy_paise = BigIntegerField(default=0)`
  - `status = ['AWAITING_OPENING_COUNT', 'COMPLETED', 'DISCREPANCY_FLAGGED']`
  - `notes = TextField(blank=True)`
- Discrepancy is permanently recorded in the audit log and cashbook report, never masked or auto-adjusted.

### 4. Offline Stock Conflict Flagging (`SYNC-11`)
- Add `has_stock_conflict = models.BooleanField(default=False)` to `Bill`.
- In `SyncEngineService._handle_bill_create`:
  - When processing incoming bills from offline outbox, query current stock for each bill item before executing the sale.
  - If `current_stock < requested_qty`, the sale will push stock negative.
  - The bill is still created and committed (no bill is ever dropped).
  - Bill is flagged with `has_stock_conflict = True`.
  - An `AuditLogEntry` is created with action `AuditAction.STOCK_CONFLICT`.
