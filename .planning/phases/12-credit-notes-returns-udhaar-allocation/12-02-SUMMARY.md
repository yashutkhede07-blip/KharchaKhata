# Plan 12-02 Summary: REST APIs for Credit Notes, Udhaar Credit Limits & Bill Allocations

## Objective
Implement serializers and ViewSets for issuing returns and credit notes, enforce customer Udhaar credit limits with Owner PIN override logging, and expose FIFO payment allocations.

## Changes Delivered
- **`backend/billing/serializers.py`**: Added `CreditNoteItemSerializer`, `CreditNoteSerializer`, and `CreateCreditNoteInputSerializer`.
- **`backend/billing/views.py`**:
  - Implemented `CreditNoteViewSet` mapped to `credit-notes` router.
  - Added Udhaar credit limit validation in `BillViewSet.create` (`UDHR-01`), requiring `owner_pin` override and creating `AuditAction.UDHAAR_LIMIT_OVERRIDDEN` log.
- **`backend/billing/urls.py`**: Registered `credit-notes` route.
- **`backend/ledgers/serializers.py`**: Exposed `allocations` in `CustomerLedgerEntrySerializer`; updated balance computation to account for `CREDIT_NOTE` entries.
- **`backend/ledgers/views.py`**:
  - Pre-computed and saved FIFO allocations in `CustomerViewSet.entries` on payment or store credit.
  - Added `@action(detail=True, methods=['get'], url_path='unpaid-bills')` to return bill-level payment tracking.
