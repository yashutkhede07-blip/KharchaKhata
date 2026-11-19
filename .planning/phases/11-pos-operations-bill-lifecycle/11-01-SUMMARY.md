# Plan 11-01 Summary: Data Models, Non-Destructive Migrations & Cancellation Stock/Udhaar Reversal Service

## Status: COMPLETE

### Key Deliverables
- **Data Models Extended (`POS-01`, `POS-02`, `POS-03`, `POS-04`)**:
  - `Shop` model (`shops/models.py`): added `owner_pin` (default `'1234'`), `max_cashier_discount_percent` (default `10`), and `max_cashier_discount_paise` (default `5000` paise = ₹50).
  - `Bill` model (`billing/models.py`): added `cancelled_at`, `cancelled_by`, `cancellation_reason`, `reprint_count`, and `resend_count`.
  - `BillItem` model (`billing/models.py`): added line-item discount tracking fields `discount_paise`, `discount_percent`, and `discount_reason`.
  - `HeldBill` model (`billing/models.py`): created parked/held bill model with `shop`, `device_id`, `label`, `customer`, `cart_data` JSON, `notes`, and audit tracking.
  - `AuditAction` enum (`audit/models.py`): added actions `DISCOUNT_APPLIED`, `BILL_CANCELLED`, `BILL_REPRINTED`, `BILL_RESENT`, `BILL_HELD`, and `BILL_RESUMED`.
- **Atomic Cancellation Reversal Engine (`POS-03`)**:
  - Implemented `BillingService.cancel_bill_atomic`:
    - Validates same-calendar-day constraint (`bill.created_at.date() == timezone.now().date()`).
    - Validates owner PIN against `shop.owner_pin`.
    - Enforces mandatory cancellation reason.
    - Atomically marks bill `CANCELLED`.
    - Restores inventory quantities via `StockService.record_movement` with `reason=StockMovementReason.RETURN`.
    - Automatically reverses customer udhaar balance by creating an offsetting `CustomerLedgerEntry` (`PAYMENT_RECEIVED`).
    - Logs immutable `AuditLogEntry` for `BILL_CANCELLED`.
- **Non-Destructive Migrations**:
  - `shops/migrations/0002_shop_max_cashier_discount_paise_and_more.py`
  - `billing/migrations/0002_bill_cancellation_reason_bill_cancelled_at_and_more.py`
  - `audit/migrations/0002_alter_auditlogentry_action.py`
  - Zero columns dropped; applied cleanly to the database.
