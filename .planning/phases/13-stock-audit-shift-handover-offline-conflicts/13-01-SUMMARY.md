# Plan 13-01 Summary: Models, Migrations & Services for Stock Adjustments, Audits, Shift Handover, and Offline Stock Conflicts

## Objective
Establish database models, migrations, and core business services for manual stock adjustments (`StockAdjustmentRequest`), physical stock audits (`PhysicalStockAudit`), shift handovers (`ShiftHandover`), and offline stock conflict tracking (`has_stock_conflict` on `Bill`).

## Changes Delivered
- **`backend/audit/models.py`**: Added `STOCK_ADJUSTMENT_REQUESTED`, `STOCK_ADJUSTMENT_APPROVED`, `STOCK_ADJUSTMENT_REJECTED`, `STOCK_AUDIT_APPROVED`, `SHIFT_HANDOVER`, and `STOCK_CONFLICT` to `AuditAction`.
- **`backend/billing/models.py`**: Added `has_stock_conflict = models.BooleanField(default=False)` to `Bill`.
- **`backend/inventory/models.py`**: Added `StockAdjustmentStatus`, `StockAdjustmentRequest`, `StockAuditStatus`, `PhysicalStockAudit`, and `PhysicalStockAuditItem`.
- **`backend/cashbook/models.py`**: Added `ShiftHandoverStatus` and `ShiftHandover`.
- **Migrations**: Applied non-destructive migrations:
  - `audit.0004_alter_auditlogentry_action`
  - `billing.0004_bill_has_stock_conflict`
  - `cashbook.0002_shifthandover`
  - `inventory.0003_physicalstockaudit_physicalstockaudititem_and_more`
- **`backend/inventory/services.py`**:
  - `StockAdjustmentService`: Handles manual adjustment requests (cashier requires owner approval, owner auto-approves) with mandatory reason/notes and atomic `StockMovement` creation.
  - `StockAuditService`: Handles physical stock audit variance reconciliation, auto-generating balancing `StockMovement` records upon owner approval.
- **`backend/cashbook/services.py`**:
  - `ShiftHandoverService`: Manages starting and completing shift handovers, verifying cash drawer counts against system cashbook balance, and flagging discrepancy without auto-correcting cash ledger entries.
- **`backend/sync/engine.py`**:
  - Updated offline sync bill ingestion: checks remaining stock; if depleted, flags `bill.has_stock_conflict = True`, logs `AuditAction.STOCK_CONFLICT`, and still commits the bill (zero bill loss).
