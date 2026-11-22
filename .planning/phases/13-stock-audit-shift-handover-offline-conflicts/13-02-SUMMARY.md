# Plan 13-02 Summary: REST APIs & Permissions for Stock Adjustments, Audits, Shift Handover, and Offline Conflicts

## Objective
Expose secure REST endpoints with role-based permissions for stock adjustments (cashier request, owner approve/reject), physical stock audits (owner approval), shift handovers (start/complete), and offline stock conflict visibility.

## Changes Delivered
- **`backend/inventory/serializers.py`**:
  - `StockAdjustmentRequestSerializer` & `CreateStockAdjustmentInputSerializer`.
  - `PhysicalStockAuditItemSerializer`, `PhysicalStockAuditSerializer`, & `CreatePhysicalStockAuditInputSerializer`.
- **`backend/inventory/views.py`**:
  - `StockAdjustmentViewSet`: Lists/creates adjustment requests; provides `@action approve` and `@action reject` restricted to `IsShopOwnerOrAdmin`.
  - `PhysicalStockAuditViewSet`: Creates physical audits; provides `@action approve` restricted to `IsShopOwnerOrAdmin`.
- **`backend/inventory/urls.py`**: Registered `stock-adjustments` and `stock-audits`.
- **`backend/cashbook/serializers.py`**:
  - `ShiftHandoverSerializer`, `StartShiftHandoverInputSerializer`, & `CompleteShiftHandoverInputSerializer`.
- **`backend/cashbook/views.py`**:
  - `ShiftHandoverViewSet`: Provides `start` (closing cashier submits count) and `complete` (incoming cashier confirms count) endpoints.
- **`backend/cashbook/urls.py`**: Registered `shift-handovers`.
- **`backend/billing/serializers.py`**: Included `has_stock_conflict` in `BillSerializer.Meta.fields`.
