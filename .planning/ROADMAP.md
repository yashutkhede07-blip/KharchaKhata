# Roadmap: SmokerKhata

**Project:** SmokerKhata — Multi-tenant shop management for Indian retail  
**Architecture:** Django 5 + DRF, React 18 + TS PWA (Dexie.js), PostgreSQL 16, django-q2 ORM broker  
**Core Value:** Zero data loss and uptime above all features — every rupee transacted must be recorded and recoverable.

---

## Milestone 1: MVP Core (Phases 1–8) — ✅ COMPLETED

| # | Phase | Goal | Requirements | Status |
|---|-------|------|--------------|--------|
| 1 | Foundation & Auth | Multi-tenant skeleton with phone OTP auth, healthz, backups | AUTH-01–08, INFR-01–08, BACK-01–05 | ✅ Complete |
| 2 | Item Master & Stock | Item catalogue with variants, stock ledger & low-stock alerts | ITEM-01–04, STCK-01–05 | ✅ Complete |
| 3 | Customer & Supplier Ledgers | Append-only udhaar and supplier ledgers with WhatsApp links | CUST-01–07, SUPP-01–04 | ✅ Complete |
| 4 | POS Billing & Cash Book | Counter billing with payment modes & cash reconciliation | BILL-01–09, CASH-01–05 | ✅ Complete |
| 5 | Offline Sync Engine | Idempotent push/pull with IndexedDB outbox & monotonic cursor | SYNC-01–10 | ✅ Complete |
| 6 | Reports & Audit Log | Sales/profit reports (Excel + PDF) and immutable audit trail | REPT-01–06, AUDT-01–04 | ✅ Complete |
| 7 | Subscriptions & Admin | Razorpay + Play Billing, plan limits, grace period, admin | SUBS-01–10, ADMN-01–03 | ✅ Complete |
| 8 | PWA, Android & Go-Live | 10 PWA screens, light/dark theme, i18n, Capacitor AAB | PWA-01–10, ANDR-01–03 | ✅ Complete |

---

## Milestone 2: Retail Operations & Inventory Integrity (Phases 9–14) — 🚀 ACTIVE

| # | Phase | Goal | Requirements | Status |
|---|-------|------|--------------|--------|
| 9 | Product Master & Bulk Import | Expanded dual-language products, variants, quick-item grid, bulk Excel/CSV import, price history & soft-deactivation | PROD-01–06 | ✅ Complete |
| 10 | Phone Number System & E.164 Identity | Universal E.164 phone numbers (+91), 10-digit validation [6-9], duplicate auto-open, sub-2s search, role masking & hardened OTP | PHON-01–07 | ✅ Complete |
| 11 | POS Operations & Bill Lifecycle | Bill park/hold & resume, per-line discounts with cashier caps, same-day bill cancel with PIN, bill reprint & resend audit | POS-01–04 | ✅ Complete |
| 12 | Credit Notes, Returns & Udhaar Allocation | Returns creating credit notes with stock restoration, udhaar credit limit enforcement with owner override, FIFO partial payment allocation | RETN-01, UDHR-01–02 | ⏳ Ready |
| 13 | Stock Audit, Shift Handover & Offline Conflicts | Stock adjustments with reason & cashier approval, physical stock count variance screen, shift handover dual-cash count, 2-device offline stock conflicts | STCK-06–07, SHFT-01, SYNC-11 | ⏳ Queued |
| 14 | Expenses, Audit Trail & Verification | Shop expense tracking feeding P&L reports, comprehensive immutable audit trail (discounts/prices/returns/cancels/stock/logins), end-to-end test suite | EXPN-01, AUDT-05, TEST-01 | ⏳ Queued |

---

## Milestone 2 Phase Details

### Phase 9: Product Master & Bulk Import (Completed ✅)
**Goal:** Expand product data model to include dual-language naming (English/Hindi), retail categories, brands, variants/flavors, pack sizes, units (`pc`, `pack`, `kg`, `ltr`), pricing (cost/selling/MRP), GST/HSN, parent-child variant architecture with independent prices and stock, quick-item grid reordering, bulk Excel/CSV import with pre-commit preview, immutable price history logging, and soft-deactivation.  
**Order:** 1st in delivery — Status: Complete ✅ (All 6 requirements verified)  
**Requirements:** PROD-01, PROD-02, PROD-03, PROD-04, PROD-05, PROD-06  
**Success Criteria:**
1. Product model extended with `name_en`, `name_hi`, category enum (Cigarette, Cold Drink, Chips, Biscuit, Maggi and Snacks, Prepared Food, Chai, Others), brand, variant/flavor, pack size, unit (`pc`, `pack`, `kg`, `ltr`), selling price, cost price, MRP, unique barcode per shop, GST/HSN, and active flag; zero columns dropped; migrations applied cleanly.
2. Parent product with child variants allows each variant to track its own distinct price, cost, barcode, and stock level.
3. Quick-item flag exposes products on POS grid; owner can customize display order via API and UI.
4. Excel/CSV bulk import parses rows, validates required fields, and provides a row-by-row error preview table without committing anything to DB until owner explicitly confirms.
5. Every price change logs timestamp, old price, new price, and modifying user in `ProductPriceHistory`; past bills retain their original historical sold price.
6. Once a product has been sold in any historical bill, attempting to delete it from API or UI performs soft-deactivation only.

**Plans:**
- **9.1** Product model expansion & migrations: Update `inventory.models.Item` with all new fields, create `ProductPriceHistory` model, and write safe non-destructive migration.
- **9.2** Parent-child variant enhancements: Ensure `ItemVariant` supports independent selling price, cost price, barcode, and stock ledger tracking.
- **9.3** Bulk import engine: Implement Excel (.xlsx) and CSV parser with pre-flight validation preview endpoint and atomic batch commit endpoint.
- **9.4** POS quick-item grid & UI updates: Update frontend Item Master and POS Quick Add screens with Hindi/English display, reorderable grid, and soft-deactivation guards.

---

### Phase 10: Phone Number System & E.164 Identity (Completed ✅)
**Goal:** Standardize all telephone numbers to E.164 format (+91XXXXXXXXXX) across customers, suppliers, staff, and auth login with 10-digit validation [6-9], duplicate auto-open flow, sub-2s search across name/phone/last-4-digits, role-based masking (cashiers see `******1234`), PII masking in logs, wa.me links, and hardened OTP policy (5-min expiry, max 3 attempts, 15-min lock).  
**Order:** 2nd in delivery — Status: Complete ✅ (All 7 requirements verified)  
**Requirements:** PHON-01, PHON-02, PHON-03, PHON-04, PHON-05, PHON-06, PHON-07  
**Success Criteria:**
1. Phone numbers across User, Customer, and Supplier models stored in E.164 format (`+91XXXXXXXXXX`); UI accepts 10 digits and auto-prepends `+91`.
2. Client and server reject phone numbers that are not exactly 10 digits or start with digits 0–5.
3. Attempting to create a customer with an existing phone number in the same shop does not create a duplicate; it returns/opens the existing customer.
4. Customer search query by full phone, last 4 digits, or name returns indexed results in under 2 seconds.
5. Serializers mask phone numbers as `******XXXX` for cashier users; only shop owner sees the full phone number; all logging utilities mask phone numbers.
6. All WhatsApp reminder and bill sharing buttons format `wa.me` URLs with the customer's E.164 number.
7. OTP verification locks for 15 minutes after 3 consecutive failed attempts; OTP code expires after 5 minutes.

**Plans:**
- **10.1** E.164 phone normalization & validator: Create reusable phone validator/normalizer utility; write migration to normalize existing phone data.
- **10.2** Customer unique phone per shop & duplicate resolution: Enforce `unique_together = ('shop', 'phone')` on `Customer`; update API create flow to open existing customer on duplicate.
- **10.3** Fast search by name, full phone, and last-4-digits: Add database indexes and optimized search viewset with < 2s response target.
- **10.4** Role-based phone masking & log sanitization: Implement DRF serializer field masking for cashiers (`******1234`) vs owners; mask phone numbers in loggers and Sentry.
- **10.5** Hardened OTP lifecycle: Update OTP model and authentication endpoints with 5-minute expiry, 3-attempt counter, and 15-minute lockout timer.

---

### Phase 11: POS Operations & Bill Lifecycle (Completed ✅)
**Goal:** Implement essential POS billing workflow enhancements: bill parking/holding with custom identifier and resumption, per-line item discounts (% or flat ₹) capped at owner-configured cashier limits with audit logging, same-day bill cancellation requiring owner PIN and reason, and bill reprint/resend with audit logging.  
**Order:** 3rd in delivery — Status: Complete ✅ (All 4 requirements verified)  
**Requirements:** POS-01, POS-02, POS-03, POS-04  
**Success Criteria:**
1. Cashier can park/hold an unfinished bill with a table/customer name; hold bill state persists in local Dexie and server; cashier can resume bill anytime without cart loss.
2. Bill items accept line discounts in % or flat ₹ amount; cashier discounts exceeding the owner-set cap are blocked unless approved; every discount is recorded in `AuditLogEntry`.
3. Cashier can cancel a bill only on the same calendar day by providing the owner's security PIN and a mandatory cancellation reason note; stock and cash drawer are reversed and cancellation is audit-logged.
4. Historical bills can be reprinted or resent via WhatsApp; every reprint action appends a reprint audit entry.

**Plans:**
- **11.1** Hold bill model & API: Create `HeldBill` model (and Dexie table) for parked carts; endpoints to park, list, resume, and discard held bills.
- **11.2** Line-item discounts & cashier caps: Add line discount fields to `BillItem`; add `max_cashier_discount_percent` to `Shop`; enforce limit in serializer; log discount in audit trail.
- **11.3** Bill cancellation with owner PIN: Add cancel bill endpoint restricted to same-day bills; verify owner PIN; reverse stock movements and cash drawer; audit-log cancellation.
- **11.4** Reprint & WhatsApp resend with audit log: Add reprint endpoint logging reprint count and user; frontend reprint button and WhatsApp resend triggers.

---

### Phase 12: Credit Notes, Returns & Udhaar Allocation (Completed ✅)
**Goal:** Build complete customer return handling via credit notes and stock restoration without editing historical bills, enforce customer credit limits on Udhaar billing with owner override logging, and implement FIFO partial payment allocation against the oldest unpaid bills on customer ledgers.  
**Order:** 4th in delivery — Status: Complete ✅ (All 3 requirements verified)  
**Requirements:** RETN-01, UDHR-01, UDHR-02  
**Success Criteria:**
1. Return transaction creates an immutable `CreditNote` linked to original bill items, restores physical stock via `StockLedgerEntry` (reason `RETURN`), and adjusts customer ledger balance or records cash refund; original `Bill` remains unedited.
2. Udhaar bill cannot be finalized if the new balance exceeds the customer's `credit_limit_paise`, unless an owner override PIN is supplied; override reason and user are recorded in audit log.
3. Partial payment received from a customer allocates funds FIFO to the oldest unpaid bill first, displaying the exact bill allocation breakdown on the ledger statement.

**Plans:**
- **12.1** Credit notes & return processing: Create `CreditNote` and `CreditNoteItem` models; API to process item returns; stock restoration and refund routing.
- **12.2** Udhaar credit limit enforcement: Implement balance check validator during billing; add owner PIN override endpoint and audit logging.
- **12.3** FIFO partial payment allocation: Implement payment allocation algorithm allocating payment amounts to oldest unpaid bills; ledger breakdown serialization.

---

### Phase 13: Stock Audit, Shift Handover & Offline Conflicts (Completed ✅)
**Goal:** Implement stock adjustments with mandatory reasons and cashier approval workflow, physical stock count variance reconciliation screen with owner approval, cashier shift handover double-cash count protocol, and two-device offline stock conflict flagging without dropping bills.  
**Order:** 5th in delivery — Status: Complete ✅ (All 4 requirements verified)  
**Requirements:** STCK-06, STCK-07, SHFT-01, SYNC-11  
**Success Criteria:**
1. Stock adjustments for damage, theft, or count error require mandatory reason notes; cashier-initiated adjustments enter a `PENDING_APPROVAL` queue until approved by owner.
2. Physical stock take screen allows entering actual counted units, computes variance vs expected stock, and commits adjustment only after owner approval.
3. Shift handover records closing cashier cash count and incoming cashier cash count; any discrepancy is highlighted and recorded, never auto-corrected.
4. When two offline devices sell the last unit of stock and sync concurrently, the server accepts the first sale and flags the second as `STOCK_CONFLICT` for owner resolution; the bill is never dropped.

**Plans:**
- **13.1** Stock adjustment approval workflow: Add `StockAdjustmentRequest` model with statuses (`PENDING`, `APPROVED`, `REJECTED`); approval endpoint for shop owner.
- **13.2** Physical stock count audit screen: Backend variance calculation endpoint and frontend stock count reconciliation UI.
- **13.3** Shift handover workflow: Create `ShiftHandover` model linking closing cashier count and opening cashier count with discrepancy metrics.
- **13.4** Offline stock conflict resolution: Enhance sync engine to detect concurrent stock exhaustion on offline bills and flag `STOCK_CONFLICT` without failing or dropping the bill.

---

### Phase 14: Expenses, Comprehensive Audit Trail & Verification (Completed ✅)
**Goal:** Track shop operational expenses feeding net profit reports, provide complete immutable audit trail coverage across discounts, price updates, returns, cancellations, stock adjustments, and staff logins, and build the mandatory automated test suite verifying all new behaviors.  
**Order:** 6th in delivery — Status: Complete ✅ (All 3 requirements verified)  
**Requirements:** EXPN-01, AUDT-05, TEST-01  

---

## Milestone 3: Tenant Isolation, Device Limits & Subscription Hardening (v1.2) — ✅ COMPLETED

### Phase 15: Tenant Isolation, Device Limits & Subscription Security (Completed ✅)
**Goal:** Deliver strict tenant isolation (shop-scoped logins, platform admin allowlist & 2FA), device limit (max 2 active devices per login via `DeviceSession`, 3rd device block, 30-day expiry, 15-min access tokens, hashed session tokens, revoke support), subscription-based access (trial, active, grace, expired read-only 403 write guard, suspended login block, Plan limits editable in admin, idempotent webhook processing), security hardening (5-min/3-attempt OTP lockout, rate limiting on login/OTP, E.164 masked, hashed tokens, immutable audit logging), and mandatory test suite.  
**Order:** 1st in delivery — Status: Complete ✅ (All 5 requirement areas & 9 mandatory tests verified)  
**Requirements:** SEC-01 (Tenant Isolation), SEC-02 (Device Limit & Sessions), SEC-03 (Subscription Access), SEC-04 (Security & Rate Limits), SEC-05 (Mandatory Test Suite)  

**Plans:**
- **15.1** Tenant isolation & shop-scoped logins: Ensure each login belongs to exactly one shop (except platform admin); enforce tenant isolation on all querysets & permissions; platform admin IP allowlist & password+OTP. ✅
- **15.2** Device limit & DeviceSession table: Track device sessions with max 2 active devices per login; reject 3rd device; 30-day inactivity expiry; 15-min access token; token rotation with reuse revocation; revocation from settings. ✅
- **15.3** Subscription-based access & plan limits: Add `SUSPENDED` state; expired read-only write blocker; suspended login blocker; editable Plan limits (max employees, max devices); raw webhook logging & idempotent processing. ✅
- **15.4** Security & rate limiting: 5-min/3-attempt OTP lockout; phone & IP rate limiting; E.164 phone masking; hashed session/refresh token storage; immutable audit logs for auth events. ✅
- **15.5** Mandatory automated test suite: Full suite covering 3rd device rejection, logout slot freeing, settings revoke, refresh token reuse revocation, expired shop 403 write guard, suspended shop login block, cross-tenant isolation, OTP lock, and offline outbox validation on revoked device. ✅

**Success Criteria:**
1. Expenses recorded with category, amount in paise, date, and payment mode; expense totals automatically deduct from gross profit in daily/weekly/monthly P&L reports.
2. Immutable audit trail covers discounts, price changes, returns, cancellations, stock adjustments, and logins; audit records cannot be edited or deleted.
3. Automated test suite passes for: duplicate phone handling, phone validation, sub-string/last-4 phone search, price history immutability, returns/cancels stock & ledger balance, two-device offline stock conflict, and hold/resume idempotency.

**Plans:**
- **14.1** Shop expense tracking & P&L integration: Create `Expense` model and API; update `reports` app to include operational expenses in net profit computations.
- **14.2** Universal audit trail hooks: Ensure all actions (discounts, price updates, returns, cancels, stock adjustments, logins) generate immutable `AuditLogEntry` records.
- **14.3** Comprehensive automated test suite: Implement tests in `tests/test_milestone2.py` verifying all mandatory criteria specified in change request.
- **14.4** Final PWA & verification pass: Verify all 6 phases working end-to-end in frontend PWA and backend API.

---

## Requirement Coverage Summary (Milestone 2)

- **Products (Phase 9):** PROD-01, PROD-02, PROD-03, PROD-04, PROD-05, PROD-06 ✓
- **Phone Numbers (Phase 10):** PHON-01, PHON-02, PHON-03, PHON-04, PHON-05, PHON-06, PHON-07 ✓
- **POS Operations (Phase 11):** POS-01, POS-02, POS-03, POS-04 ✓
- **Returns & Udhaar (Phase 12):** RETN-01, UDHR-01, UDHR-02 ✓
- **Stock & Shifts (Phase 13):** STCK-06, STCK-07, SHFT-01, SYNC-11 ✓
- **Expenses & Auditing (Phase 14):** EXPN-01, AUDT-05, TEST-01 ✓

**Total Milestone 2 Requirements:** 26/26 Mapped  
**Grand Total (Milestones 1 + 2):** 109 Requirements Mapped across 14 Phases.
