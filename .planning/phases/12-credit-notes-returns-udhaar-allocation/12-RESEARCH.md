# Phase 12 Research: Credit Notes, Returns & Udhaar Allocation

## Requirements Covered
- **RETN-01**: Customer returns create a credit note and restore inventory stock; adjust customer balance or issue cash refund; original bill is never edited.
- **UDHR-01**: Udhaar limit enforcement: customer balance cannot exceed credit limit without owner PIN override; override is audit-logged.
- **UDHR-02**: Partial payment allocation: payments are allocated FIFO to the oldest unpaid bill first, and allocation breakdown is displayed on the customer ledger.

---

## 1. Schema & Model Design (Non-Destructive)

### 1.1 `CreditNote` & `CreditNoteItem` Models (`billing/models.py`)
- `CreditNote`:
  - `id`: UUIDPrimaryKey
  - `shop`: ForeignKey(Shop, on_delete=CASCADE, related_name='credit_notes', db_index=True)
  - `credit_note_number`: CharField(max_length=100, db_index=True) — formatted as `{shop.prefix}-CN-{sequence:06d}`
  - `original_bill`: ForeignKey(Bill, on_delete=models.PROTECT, related_name='credit_notes')
  - `customer`: ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL, related_name='credit_notes')
  - `refund_mode`: CharField(choices=[('CASH', 'Cash Refund'), ('CUSTOMER_CREDIT', 'Store Credit / Udhaar Adjustment')], default='CASH')
  - `total_amount_paise`: BigIntegerField()
  - `reason`: TextField(blank=True, default='')
  - `created_by`: ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)
  - `created_at`: DateTimeField(auto_now_add=True)
- `CreditNoteItem`:
  - `id`: UUIDPrimaryKey
  - `credit_note`: ForeignKey(CreditNote, on_delete=CASCADE, related_name='items')
  - `bill_item`: ForeignKey(BillItem, on_delete=models.PROTECT, related_name='credit_note_items')
  - `item`: ForeignKey(Item, on_delete=models.PROTECT, related_name='credit_note_items')
  - `variant`: ForeignKey(ItemVariant, null=True, blank=True, on_delete=models.SET_NULL, related_name='credit_note_items')
  - `item_name`: CharField(max_length=150)
  - `quantity`: PositiveIntegerField()
  - `unit_price_paise`: BigIntegerField()
  - `subtotal_paise`: BigIntegerField()

### 1.2 `CustomerLedgerEntry` Model Expansion (`ledgers/models.py`)
- Add field:
  - `allocations = models.JSONField(default=list, blank=True)`
    - Stores array: `[{bill_id: str, bill_number: str, amount_paise: int, bill_date: str, remaining_balance_paise: int}]`
- `CustomerEntryType` choices:
  - Add `CREDIT_NOTE = 'CREDIT_NOTE', 'Credit Note (Return)'`

### 1.3 `AuditAction` Choices Expansion (`audit/models.py`)
- Add actions:
  - `CREDIT_NOTE_ISSUED = 'CREDIT_NOTE_ISSUED', 'Credit Note Issued'`
  - `UDHAAR_LIMIT_OVERRIDDEN = 'UDHAAR_LIMIT_OVERRIDDEN', 'Udhaar Limit Overridden'`

---

## 2. Business Logic & Constraints

### 2.1 Customer Return Flow (`RETN-01`)
- **Immutability of Original Bill**:
  - The historical `Bill` record is **never** edited or deleted. Past sales metrics remain historically accurate.
- **Stock Restoration**:
  - For every returned item/variant and quantity:
    - Call `StockService.record_movement(...)` with positive delta (`+quantity`), `reason=StockMovementReason.RETURN`, `reference_id=credit_note.credit_note_number`, and `notes=f"Return on CN {credit_note.credit_note_number}: {reason}"`.
- **Refund Modes**:
  - **CASH**: Cash refunded directly to customer at counter; no adjustment to customer ledger.
  - **CUSTOMER_CREDIT**: Creates an immutable `CustomerLedgerEntry` with `entry_type=CustomerEntryType.CREDIT_NOTE` (or `PAYMENT_RECEIVED`) for `total_amount_paise`, automatically reducing the customer's outstanding balance.
- **Audit Log**:
  - Record `AuditLogEntry` with action `AuditAction.CREDIT_NOTE_ISSUED`.

### 2.2 Udhaar Credit Limit Enforcement (`UDHR-01`)
- When creating a bill with Udhaar (or recording an udhaar ledger entry):
  - Check `customer.credit_limit_paise > 0`. (0 = unlimited).
  - Calculate `current_balance`: sum of `CREDIT_GIVEN` minus sum of `PAYMENT_RECEIVED` and `CREDIT_NOTE`.
  - Calculate `projected_balance = current_balance + udhaar_amount_paise`.
  - If `projected_balance > customer.credit_limit_paise`:
    - Check if request contains `owner_pin`.
    - If `owner_pin == shop.owner_pin`:
      - Allow bill creation.
      - Log `AuditLogEntry` with action `AuditAction.UDHAAR_LIMIT_OVERRIDDEN`, recording `customer_id`, `credit_limit_paise`, `current_balance`, and `new_balance`.
    - If missing or invalid:
      - Raise `exceptions.PermissionDenied(f"Customer credit limit of ₹{customer.credit_limit_paise/100:.2f} exceeded. Current balance is ₹{current_balance/100:.2f}. Owner PIN required.")`.

### 2.3 FIFO Partial Payment Allocation (`UDHR-02`)
- When recording a `PAYMENT_RECEIVED` entry on a customer's ledger:
  - Fetch all bills for this customer with `udhaar_amount_paise > 0` and status `COMPLETED`, ordered chronologically (`created_at ASC` — FIFO).
  - Calculate prior payment allocations across historical ledger entries.
  - Greedily allocate the incoming payment:
    ```python
    remaining_payment = payment_amount_paise
    allocations = []
    for bill in unpaid_bills:
        if remaining_payment <= 0:
            break
        bill_outstanding = bill.udhaar_amount_paise - bill.already_allocated_paise
        if bill_outstanding <= 0:
            continue
        allocated = min(bill_outstanding, remaining_payment)
        remaining_payment -= allocated
        allocations.append({
            'bill_id': str(bill.id),
            'bill_number': bill.bill_number,
            'allocated_paise': allocated,
            'bill_date': bill.created_at.strftime('%Y-%m-%d %H:%M'),
            'bill_remaining_paise': bill_outstanding - allocated
        })
    ```
  - Store `allocations` in `CustomerLedgerEntry.allocations`.
  - Provide endpoint `/api/ledgers/customers/{id}/unpaid-bills/` to return the bill-level outstanding breakdown (bill_number, total_udhaar, paid_amount, remaining_amount, status: UNPAID/PARTIALLY_PAID/PAID).

---

## 3. Plan Decomposition

- **Plan 12-01**: Models, Migrations & Core Services (`CreditNote`, `CreditNoteItem`, `CustomerLedgerEntry.allocations`, `AuditAction` enum expansion, `CreditNoteService`, FIFO allocation engine).
- **Plan 12-02**: REST API Endpoints & Validations (`CreditNoteViewSet`, Udhaar limit check with owner PIN override in `BillingService` and `CustomerViewSet`, `/api/ledgers/customers/{id}/unpaid-bills/`).
- **Plan 12-03**: Frontend UI Integration & Phase 12 Automated Verification Suite (Customer ledger bill allocation breakdown, Udhaar limit warning & PIN override modal in POS, Return/Credit Note modal in POS/Bill History, full pytest test suite in `test_returns_and_udhaar_phase12.py`).
