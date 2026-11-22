# Plan 12-01 Summary: Data Models, Migrations & Core Services for Credit Notes and FIFO Allocation

## Objective
Establish database models for returns (`CreditNote`, `CreditNoteItem`), customer allocations on ledger entries, and core business services (`CreditNoteService`, `FifoAllocationService`).

## Changes Delivered
- **`backend/billing/models.py`**: Added `RefundMode` (`CASH`, `CUSTOMER_CREDIT`), `CreditNote`, and `CreditNoteItem`.
- **`backend/ledgers/models.py`**: Added `CustomerEntryType.CREDIT_NOTE` and `allocations` JSONField to `CustomerLedgerEntry`.
- **`backend/audit/models.py`**: Added `CREDIT_NOTE_ISSUED` and `UDHAAR_LIMIT_OVERRIDDEN` to `AuditAction`.
- **`backend/billing/services.py`**: Added `CreditNoteService` for atomic credit note creation, stock restoration, customer credit ledger updates, and audit logging.
- **`backend/ledgers/services.py`**: Added `FifoAllocationService` for computing deterministic payment allocations across unpaid historical udhaar bills.
- **Migrations**: Generated and applied non-destructive migrations `0003_alter_auditlogentry_action`, `0003_creditnote_creditnoteitem`, `0004_customerledgerentry_allocations_and_more`.
