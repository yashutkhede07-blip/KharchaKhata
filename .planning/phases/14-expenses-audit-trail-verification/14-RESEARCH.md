# Phase 14 Research: Expenses, Comprehensive Audit Trail & Verification

## Problem Statement & Scope
Phase 14 completes Milestone 2 (v1.1) of SmokerKhata by implementing:
1. **`EXPN-01`**: Shop expenses tracking (category, amount in paise, date, payment mode) and automatic integration into P&L net profit report.
2. **`AUDT-05`**: Comprehensive immutable audit trail guaranteeing coverage across discounts, price changes, returns, cancels, stock adjustments, and staff logins; strict audit immutability (cannot be edited or deleted).
3. **`TEST-01`**: End-to-end mandatory automated test suite verifying all non-negotiable Milestone 2 features: duplicate phone handling, phone validation, sub-string/last-4 search, price history immutability, returns/cancels, concurrent offline sales of last stock unit, and hold/resume idempotency.

## Architectural Findings
1. **Expenses (`EXPN-01`)**:
   - `cashbook` already manages `CashTransaction` and shift handovers. Adding `Expense` with fields `shop`, `category` (RENT, UTILITIES, SALARY, SUPPLIES, TEA_SNACKS, REPAIRS, OTHER), `amount_paise`, `date`, `payment_mode` (CASH, UPI, BANK_TRANSFER, CHEQUE, OTHER), `notes`, and `created_by`.
   - If payment mode is CASH, optionally record a `CashTransaction` (reason CASH_OUT) to synchronize physical cash drawer balance.
   - In `backend/reports/services.py`, `ReportCalculationService.get_sales_profit_summary`:
     Calculate `total_expenses_paise` and derive `net_profit_paise = gross_profit_paise - total_expenses_paise`.
2. **Comprehensive Audit Log (`AUDT-05`)**:
   - `backend/audit/models.py`: Ensure `AuditAction` has `PRICE_CHANGED` and `STAFF_LOGIN`.
   - In `VerifyOTPView`, log `AuditAction.STAFF_LOGIN`.
   - In `ItemViewSet.perform_update` and variant updates, log `AuditAction.PRICE_CHANGED`.
   - Existing actions already cover discounts (`DISCOUNT_APPLIED`), cancels (`BILL_CANCELLED`), returns (`CREDIT_NOTE_ISSUED`), and stock adjustments (`STOCK_ADJUSTMENT_REQUESTED/APPROVED/REJECTED`).
   - `AuditLogEntry` model already raises `ValueError` in `save(update)` and `delete()`.
3. **Mandatory Test Suite (`TEST-01`)**:
   - `backend/tests/test_milestone2_comprehensive.py` will assert all required scenarios deterministically.
