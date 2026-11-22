# SmokerKhata

## What This Is

SmokerKhata is a production-ready, multi-tenant shop management system designed for small retail shops in India that sell cigarettes, cold drinks, chips, and prepared food (maggi, french fries, nuggets, chai). It is a mobile-first Progressive Web App with offline-first sync, a Python/Django backend, and a signed Android AAB, targeting shop owners and their staff who need reliable POS billing, udhaar (credit) ledger management, stock tracking, and cash book reconciliation — with zero data loss as the top non-negotiable.

## Core Value

**Zero data loss and uptime above all features** — every rupee transacted must be recorded and recoverable, even on a low-end Android phone with intermittent connectivity.

## Business Context

- **Customer**: Small retail shop owners and managers in India (cigarettes, cold drinks, chips, prepared food)
- **Revenue model**: SaaS subscriptions — Monthly / Quarterly / Yearly plans via Razorpay (web) and Google Play Billing (Android)
- **Success metric**: Monthly Recurring Revenue (MRR); churn tracked per shop in Django admin
- **Strategy notes**: Free 14-day trial (no card required); data never deleted after expiry; 90-day export window post-expiry

---

## Milestone History

### Milestone 1: MVP Core (v1.0) — ✅ COMPLETED
Completed all 8 phases (83 requirements): Foundation & Auth, Item Master & Stock, Customer & Supplier Ledgers, POS Billing & Cash Book, Offline Sync Engine, Reports & Audit Log, Subscriptions & Admin, PWA Frontend & Capacitor configuration.

---

### Milestone 2: Retail Operations & Inventory Integrity (v1.1) — ✅ COMPLETED

**Scope:**
1. **Products (new & expanded)**: Dual-language naming (English & Hindi), standard Indian retail categories, brand, variant/flavor, pack size, units (`pc`, `pack`, `kg`, `ltr`), selling/cost/MRP, unique barcode per shop, GST/HSN, parent-child variant architecture with independent prices and stock, quick-item grid with owner reordering, bulk Excel/CSV import with pre-commit validation preview, immutable price change history, soft-deactivation only.
2. **Phone Numbers & E.164**: Global E.164 (+91XXXXXXXXXX) auto-formatting, strict 10-digit validation [6-9], unique customer phone per shop with automatic open-existing on duplicate, sub-2s search across name/phone/last-4-digits, role-based masking (cashiers see `******1234`, owners see full number), log PII masking, wa.me links, hardened OTP (5-min expiry, 3 attempts max, 15-min lock).
3. **Essential POS & Operations**:
   - Bill park / hold and resume later
   - Per-line % or flat discounts with cashier maximum limit and audit logging
   - Credit notes & return processing with stock restoration and customer balance / cash refund without editing historical bills
   - Same-day bill cancel with owner PIN and mandatory reason
   - Historical bill reprint & WhatsApp resend with reprint audit logging
   - Udhaar credit limits with owner override logging
   - FIFO partial payment allocation against oldest unpaid bills
   - Stock adjustments with reason and cashier approval workflow
   - Physical stock count variance approval screen
   - Cashier shift handover dual cash count with discrepancy flagging
   - Expense tracking feeding P&L reports
   - Offline two-device stock conflict resolution flag (never dropping bills)
   - Comprehensive, immutable audit trail covering discounts, price updates, returns, cancellations, stock adjustments, and logins.
4. **Mandatory Tests**: Full automated coverage for phone validation/search, price history immutability, returns/cancels, concurrent offline sales of last unit, and hold/resume idempotency.

---

## Completed Requirements (Milestone 2)

### 1. Products
- [x] PROD-01: Product model expanded with name_en, name_hi, category, brand, variant/flavor, pack_size, unit (`pc`, `pack`, `kg`, `ltr`), selling_price_paise, cost_price_paise, mrp_paise, barcode, gst_category, hsn_code, is_active.
- [x] PROD-02: Parent-child variant hierarchy where child variants have their own price, cost, barcode, and stock.
- [x] PROD-03: Quick-item flag with owner-configurable POS grid display ordering.
- [x] PROD-04: Bulk Excel/CSV product import with row-by-row error preview table; atomic commit only after owner confirmation.
- [x] PROD-05: ProductPriceHistory logging date, old_price, new_price, user; past bills retain original historical price.
- [x] PROD-06: Strict soft-deactivation for products that have ever been sold; hard delete permanently prohibited.

### 2. Phone Numbers & Identity
- [x] PHON-01: E.164 format (+91XXXXXXXXXX) stored for all phones; auto-prepends +91 from 10-digit input.
- [x] PHON-02: Server & client validation: exactly 10 digits starting with 6, 7, 8, or 9.
- [x] PHON-03: Shop-scoped unique customer phone; entering existing phone opens existing customer record.
- [x] PHON-04: Customer search by full phone, last 4 digits, or name with < 2.0s response.
- [x] PHON-05: Role-based phone masking (cashiers see `******1234`, owners see full number); PII phone masking in all logs.
- [x] PHON-06: Automated wa.me reminder and bill links constructed from stored E.164 phone.
- [x] PHON-07: Hardened OTP policy: 5-minute expiry, max 3 invalid attempts, followed by 15-minute lock.

### 3. POS Billing Lifecycle & Pricing
- [x] POS-01: Park / Hold unfinished bills with custom identifier; retrieve and resume without losing cart state.
- [x] POS-02: Line-item discounts (% or flat ₹ amount); enforce cashier maximum discount cap; audit-log all discounts.
- [x] POS-03: Same-day bill cancellation requiring owner PIN and reason; immutable cancellation audit log.
- [x] POS-04: Bill reprint and WhatsApp resend from bill history; log each reprint in audit log.

### 4. Returns, Credit Notes & Udhaar Allocation
- [x] RETN-01: Return flow generating credit note and restoring inventory stock; refund via cash or customer ledger without altering original bill.
- [x] UDHR-01: Enforce customer credit limit on Udhaar billing; require owner override PIN for exceptions; audit-log override.
- [x] UDHR-02: Partial payments allocated FIFO to oldest unpaid bills with allocation breakdown displayed in customer ledger.

### 5. Stock Audit, Shift Handover & Offline Conflicts
- [x] STCK-06: Stock adjustments require mandatory reason; cashier adjustments queued for owner approval.
- [x] STCK-07: Physical stock take / count screen displaying counted vs expected variance with owner approval commit.
- [x] SHFT-01: Cashier shift handover workflow (closing cashier count + opening cashier count) with discrepancy flagging (never auto-corrected).
- [x] SYNC-11: Two-device offline sale of last stock unit flags second device's transaction as "stock conflict" for owner resolution; bill is never dropped.

### 6. Expenses & Comprehensive Audit Log
- [x] EXPN-01: Shop expense tracking (category, amount_paise, date, payment_mode) feeding net profit reports.
- [x] AUDT-05: Comprehensive audit trail spanning discounts, price changes, returns, cancellations, stock adjustments, and staff logins; strictly immutable (no edit/delete).

---

## Out of Scope (Milestone 2)

- Prepared food recipes and fryer log UI (data models remain in backend, UI deferred to Phase 3)
- Multi-shop switcher, loyalty points, formal GST B2B tax invoice format (Phase 3)
- Thermal Bluetooth ESC/POS printing (PDF and WhatsApp only)
- Regulated / age-restricted product compliance features (ask before adding)
- Redis / Celery (remains django-q2 with Postgres ORM broker)
- Dropping any database columns or hard deletes (append/soft-delete only)

---

## Constraints

- **Architecture**: Keep existing Django 5 + DRF backend, React 18 + TS PWA with Dexie.js offline store, PostgreSQL 16.
- **Sync & UI**: Preserve existing sync engine, design tokens, light/dark themes, and mobile-first touch layout.
- **Data Integrity**: Never drop a column; write migrations for every model change.
- **Delivery**: Execute strictly in the order listed.
