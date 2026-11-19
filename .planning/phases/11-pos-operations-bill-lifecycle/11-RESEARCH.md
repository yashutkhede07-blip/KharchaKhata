# Phase 11 Research: POS Operations & Bill Lifecycle

## Requirements Covered
- **POS-01**: Hold bill: cashier can park an unfinished bill with custom name/number and resume it later.
- **POS-02**: Line-item discounts: support per-line % or flat ₹ discount; cashiers are capped at an owner-configured maximum; all discounts are audit-logged.
- **POS-03**: Cancel bill: allowed only on the same day, requires owner PIN and mandatory reason; fully logged; restores inventory stock and reverses udhaar if applicable.
- **POS-04**: Reprint & WhatsApp resend: past bills can be reprinted or resent via WhatsApp from history; reprint action is audit-logged.

---

## 1. Schema & Model Design (Non-Destructive)

### 1.1 `Shop` Model Expansion (`shops/models.py`)
- `owner_pin = models.CharField(max_length=128, default='1234', blank=True)`
  - Stores a 4-to-6 digit PIN used for managerial overrides (discount limit overrides, same-day bill cancellation).
- `max_cashier_discount_percent = models.PositiveIntegerField(default=10)`
  - Maximum line-item discount percent a Cashier role can apply without Owner PIN override.
- `max_cashier_discount_paise = models.BigIntegerField(default=5000)`
  - Maximum flat discount in paise (₹50) a Cashier can apply per line without Owner PIN override.

### 1.2 `BillItem` Model Expansion (`billing/models.py`)
- `discount_paise = models.BigIntegerField(default=0)`
  - Flat discount in paise applied to this line item.
- `discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0.0)`
  - Percentage discount applied to this line item.
- `discount_reason = models.CharField(max_length=255, blank=True, default='')`
- Note: `subtotal_paise` reflects the discounted line amount (`(unit_price * quantity) - discount_paise`).

### 1.3 `Bill` Model Expansion (`billing/models.py`)
- `cancelled_at = models.DateTimeField(null=True, blank=True)`
- `cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='bills_cancelled')`
- `cancellation_reason = models.TextField(blank=True, default='')`
- `reprint_count = models.PositiveIntegerField(default=0)`
- `resend_count = models.PositiveIntegerField(default=0)`

### 1.4 `HeldBill` Model (`billing/models.py`)
- `id`: UUIDPrimaryKey
- `shop`: ForeignKey(Shop, on_delete=CASCADE, related_name='held_bills')
- `device_id`: CharField(max_length=50, default='COUNTER1')
- `label`: CharField(max_length=100) — e.g. "Table 3", "Ramesh Bhai", "Token 15"
- `customer`: ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL)
- `cart_data`: JSONField — array of cart items: `[{item_id, variant_id, name, quantity, unit_price_paise, discount_type, discount_value, discount_paise}]`
- `notes`: TextField(blank=True, default='')
- `created_by`: ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
- `created_at`: DateTimeField(auto_now_add=True)
- `updated_at`: DateTimeField(auto_now=True)
- Important: Holding a bill does **not** decrement stock. Stock decrement occurs only when the bill is completed.

### 1.5 `AuditAction` Choices Expansion (`audit/models.py`)
- Add actions:
  - `DISCOUNT_APPLIED = 'DISCOUNT_APPLIED', 'Discount Applied'`
  - `BILL_CANCELLED = 'BILL_CANCELLED', 'Bill Cancelled'`
  - `BILL_REPRINTED = 'BILL_REPRINTED', 'Bill Reprinted'`
  - `BILL_RESENT = 'BILL_RESENT', 'Bill Resent via WhatsApp'`
  - `BILL_HELD = 'BILL_HELD', 'Bill Held'`
  - `BILL_RESUMED = 'BILL_RESUMED', 'Bill Resumed'`

---

## 2. Business Logic & Constraints

### 2.1 Hold Bill Lifecycle (`POS-01`)
- **Hold**: Cashier clicks "Hold Bill", inputs label/token. Client saves locally in IndexedDB (offline-first) and syncs to `POST /api/billing/held-bills/`. Cart is cleared.
- **List**: `GET /api/billing/held-bills/?shop_id=...` lists all active held bills.
- **Resume**: Cashier clicks "Resume", cart is restored with all items and line discounts. The `HeldBill` is deleted from backend and IndexedDB.
- **Stock Guard**: Stock remains unaffected while held.

### 2.2 Line-Item Discounts & Cashier Caps (`POS-02`)
- Discount types supported: `PERCENT` (e.g., 5%) or `FLAT` (e.g., ₹10 / 1000 paise).
- Cashier cap check:
  - If user is `CASHIER` and `percent > shop.max_cashier_discount_percent` or `flat_paise > shop.max_cashier_discount_paise`:
    - Requires owner PIN override in request payload (`owner_pin`).
    - If PIN matches shop owner PIN, proceed and flag override in audit log.
    - If PIN missing or invalid, return HTTP 403 with error explaining max discount allowed.
- Audit entry created for each bill with discounts, logging line item names, discount amounts, and any owner PIN override.

### 2.3 Same-Day Bill Cancellation (`POS-03`)
- **Same-Day Verification**:
  ```python
  if bill.created_at.date() != timezone.now().date():
      raise ValidationError("Bills can only be cancelled on the same calendar day.")
  ```
- **Status Check**: Bill must currently be in `BillStatus.COMPLETED`. Cannot cancel an already cancelled bill.
- **Owner PIN Verification**:
  - Request must supply `owner_pin` and non-empty `reason`.
  - Validate `owner_pin == shop.owner_pin`.
- **Stock Restoration**:
  - For each `BillItem` in `bill.items.all()`, call `StockService.record_movement` with positive delta (`+item.quantity`) and reason `StockMovementReason.RETURN` (or `SALE_CANCEL`), with notes `f"Cancelled Bill {bill.bill_number}: {reason}"`.
- **Udhaar Reversal**:
  - If bill had `udhaar_amount_paise > 0` and an associated customer:
    - Create offsetting `CustomerLedgerEntry` with `entry_type=CustomerEntryType.PAYMENT_RECEIVED` (or credit reversal) for `udhaar_amount_paise`, with notes `f"Reversal for Cancelled Bill {bill.bill_number}"`.
- **Status Update**:
  - Set `bill.status = BillStatus.CANCELLED`, `bill.cancelled_at = timezone.now()`, `bill.cancelled_by = user`, `bill.cancellation_reason = reason`.
- **Audit Logging**:
  - Write `AuditLogEntry` with action `BILL_CANCELLED`, recording old values (`status: COMPLETED`), new values (`status: CANCELLED`), and reason.

### 2.4 Bill Reprint & WhatsApp Resend (`POS-04`)
- **Reprint Endpoint**: `POST /api/billing/bills/{id}/reprint/`
  - Increments `reprint_count`.
  - Creates `AuditLogEntry` with action `BILL_REPRINTED`.
  - Returns bill data formatted for POS thermal / browser print.
- **WhatsApp Resend Endpoint**: `POST /api/billing/bills/{id}/resend-whatsapp/`
  - Increments `resend_count`.
  - Creates `AuditLogEntry` with action `BILL_RESENT`.
  - Returns canonical `whatsapp_url` with updated bill details.

---

## 3. Plan Decomposition

- **Plan 11-01**: Models, Database Migrations, and Core Services (Shop owner_pin & discount caps, Bill & BillItem discount/cancellation fields, HeldBill model, Stock cancellation reversal service, AuditAction choices, migration).
- **Plan 11-02**: DRF Serializers & ViewSets (HeldBillViewSet, BillViewSet actions: cancel, reprint, resend-whatsapp, owner PIN validation, discount validation).
- **Plan 11-03**: Frontend POS UI Integration & Automated Verification Suite (Hold bill modal & list, Line discounts with cashier limit warnings & PIN modal, Bill Cancel modal, Reprint & Resend buttons, offline Dexie held bills, and full pytest test suite in `test_pos_operations_phase11.py`).
