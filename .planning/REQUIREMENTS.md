# Requirements: SmokerKhata

**Core Value:** Zero data loss and uptime above all features — every rupee transacted must be recorded and recoverable, even on a low-end Android phone with intermittent connectivity.

---

## Milestone 1: MVP Core (v1.0) — ✅ COMPLETED

### Authentication & Multi-Tenancy
- [x] **AUTH-01**: Owner can sign up with a 10-digit phone number and receive an OTP via SMS
- [x] **AUTH-02**: Owner can log in with phone + OTP; session and JWT issued on success
- [x] **AUTH-03**: Owner can create multiple shops under a single account
- [x] **AUTH-04**: Owner can invite staff with roles: manager or cashier
- [x] **AUTH-05**: Cashier cannot view reports or edit past bills without explicit owner permission grant
- [x] **AUTH-06**: Every API endpoint enforces a DRF permission class tied to the user's shop role
- [x] **AUTH-07**: OTP endpoint is rate-limited (max 5 attempts per 10 minutes per phone number)
- [x] **AUTH-08**: JWT is used for API clients; session auth is used for Django admin only

### Customer Ledger (Udhaar)
- [x] **CUST-01**: Owner/manager can add a customer with name and optional 10-digit phone number
- [x] **CUST-02**: Staff can add a credit entry (udhaar given) with amount, note, and IST timestamp
- [x] **CUST-03**: Staff can add a payment entry (udhaar received) with amount, note, and IST timestamp
- [x] **CUST-04**: Customer ledger displays entries in append-only order with running balance
- [x] **CUST-05**: Customer list is sortable by highest outstanding balance
- [x] **CUST-06**: WhatsApp reminder link (wa.me) is generated from customer's phone number and balance
- [x] **CUST-07**: Aging report shows days since oldest unpaid entry per customer

### Supplier Ledger
- [x] **SUPP-01**: Owner/manager can add a supplier with name, phone, and address
- [x] **SUPP-02**: Staff can record a purchase bill (supplier, items, amounts, date)
- [x] **SUPP-03**: Staff can record a payment made to a supplier
- [x] **SUPP-04**: Supplier ledger shows purchase bills, payments, and balance due

### Item Master & Stock (v1.0)
- [x] **ITEM-01**: Owner/manager can create an item with category, name, selling price, cost price, barcode, GST, active flag
- [x] **ITEM-02**: Owner/manager can create variants of an item
- [x] **ITEM-03**: Owner/manager can mark an item inactive (soft-delete; item still appears in past bills)
- [x] **ITEM-04**: Item list is filterable by category and shows active/inactive status
- [x] **STCK-01**: Purchase entry records stock received (supplier, items, quantities, cost)
- [x] **STCK-02**: Selling an item auto-decrements stock in the same atomic transaction
- [x] **STCK-03**: Stock changes are recorded as ledger entries; direct edits to stock column are prohibited
- [x] **STCK-04**: Low-stock threshold per item triggers visual alert on dashboard and stock screen
- [x] **STCK-05**: Dead-stock report identifies items with no sales in N days

### POS Billing & Cash Book (v1.0)
- [x] **BILL-01**: Cashier can search items by name or scan barcode from POS
- [x] **BILL-02**: POS shows a quick-add grid of frequently used items
- [x] **BILL-03**: Cashier can add items from multiple categories in one bill
- [x] **BILL-04**: Cashier can adjust quantity for each line item in the bill
- [x] **BILL-05**: Bill supports four payment modes: Cash, UPI, Udhaar, Split
- [x] **BILL-06**: Unique bill numbers per shop: `{shop_prefix}-{device_id}-{local_sequence}`
- [x] **BILL-07**: Completed bill can be printed or shared via WhatsApp
- [x] **BILL-08**: Offline bills are created in IndexedDB and synced on reconnection
- [x] **BILL-09**: Double-sale prevented via atomic transaction and `select_for_update`
- [x] **CASH-01**: Cashier records opening cash float at shift start
- [x] **CASH-02**: Cash sales from billing automatically credit the day's cash drawer
- [x] **CASH-03**: Staff can record cash-in and cash-out entries with reason
- [x] **CASH-04**: Cashier records actual physical cash at day close
- [x] **CASH-05**: System compares expected vs actual cash and flags discrepancies

### Sync, Reports, Subscriptions & PWA (v1.0)
- [x] **SYNC-01**–**10**: Offline sync engine with monotonic cursor, idempotency, and Dexie.js
- [x] **REPT-01**–**06**: Daily/weekly/monthly sales, gross profit, Excel (.xlsx) and PDF (.pdf) export
- [x] **AUDT-01**–**04**: Immutable audit log with user, timestamp, old/new values
- [x] **SUBS-01**–**10**: Subscriptions, 14-day trial, Razorpay, Google Play Billing
- [x] **PWA-01**–**10**: React 18 PWA, Tailwind CSS, dark/light theme, i18n English/Hindi
- [x] **ANDR-01**–**03**: Signed Capacitor Android configuration and build guide

---

## Milestone 2: Retail Operations & Inventory Integrity (v1.1) — 🚀 ACTIVE

### 1. Products (Expanded Module)
- [x] **PROD-01**: Product model has name (English and Hindi), category (Cigarette, Cold Drink, Chips, Biscuit, Maggi and Snacks, Prepared Food, Chai, Others), brand, variant or flavor, pack size, unit (`pc`, `pack`, `kg`, `ltr`), selling price, cost price, MRP, optional barcode (unique per shop), GST category (HSN optional), and active flag.
- [x] **PROD-02**: Parent-child product variants: parent product has child variants (e.g. Maggi masala, Maggi chicken) where each variant maintains its own independent price, cost, barcode, and stock.
- [x] **PROD-03**: Quick-item flag: products marked as quick items appear on the POS grid, and shop owner can reorder the grid display sequence.
- [x] **PROD-04**: Bulk import from Excel or CSV with pre-save row-by-row error preview; nothing is committed until owner confirms.
- [x] **PROD-05**: Price history logging: every price change logs timestamp, old price, new price, and modifying user. Past bills retain original selling price.
- [x] **PROD-06**: Product deactivation policy: products are never hard-deleted; once sold, they can only be deactivated.

### 2. Phone Numbers & Identity
- [ ] **PHON-01**: Store all phone numbers in standard E.164 format (+91XXXXXXXXXX) across customers, suppliers, staff, and auth login. Client inputs 10 digits and +91 is added automatically.
- [ ] **PHON-02**: Client and server validation ensuring exactly 10 digits with first digit between 6 and 9.
- [ ] **PHON-03**: Unique customer phone per shop; entering an existing phone automatically opens the existing customer profile instead of duplicating.
- [ ] **PHON-04**: Customer search by full phone, last 4 digits, or name with results returning in under 2 seconds.
- [ ] **PHON-05**: Role-based phone visibility: cashiers see only masked phone (`******1234`), owner sees full number. Phones are masked in application logs.
- [ ] **PHON-06**: WhatsApp reminder and bill links use `wa.me` links constructed from the stored E.164 phone number.
- [ ] **PHON-07**: OTP policy: OTP expires in 5 minutes, allows max 3 attempts, followed by a 15-minute lockout.

### 3. POS Operations & Bill Lifecycle
- [ ] **POS-01**: Hold bill: cashier can park an unfinished bill with custom name/number and resume it later.
- [ ] **POS-02**: Line-item discounts: support per-line % or flat ₹ discount; cashiers are capped at an owner-configured maximum; all discounts are audit-logged.
- [ ] **POS-03**: Cancel bill: allowed only on the same day, requires owner PIN and mandatory reason; fully logged.
- [ ] **POS-04**: Reprint & WhatsApp resend: past bills can be reprinted or resent via WhatsApp from history; reprint action is audit-logged.

### 4. Returns, Credit Notes & Udhaar Allocation
- [ ] **RETN-01**: Returns create a credit note and restore inventory stock; adjust customer balance or issue cash refund; original bill is never edited.
- [ ] **UDHR-01**: Udhaar limit enforcement: customer balance cannot exceed credit limit without owner PIN override; override is audit-logged.
- [ ] **UDHR-02**: Partial payment allocation: payments are allocated FIFO to the oldest unpaid bill first, and allocation breakdown is displayed on the customer ledger.

### 5. Stock Audit, Shift Handover & Offline Conflicts
- [ ] **STCK-06**: Stock adjustment: adjustments for damage, theft, or count correction require mandatory reason; cashiers require owner approval.
- [ ] **STCK-07**: Physical stock count: dedicated screen to input counted quantities, compute discrepancy variance, and submit for owner approval.
- [ ] **SHFT-01**: Shift handover: closing cashier records cash count, opening cashier records cash count; discrepancies are flagged and never auto-corrected.
- [ ] **SYNC-11**: Stock conflict handling: if two devices sell the last unit offline, server accepts the first sale and flags the second as "stock conflict" for owner resolution; bill is never dropped.

### 6. Expenses & Comprehensive Audit Log
- [ ] **EXPN-01**: Shop expenses: track category, amount (paise), date, and payment mode; expense totals feed the P&L profit report.
- [ ] **AUDT-05**: Immutable audit log covers discounts, price changes, returns, cancels, stock adjustments, and staff logins; audit entries cannot be edited or deleted.
- [ ] **TEST-01**: Mandatory test suite covering duplicate phone handling, phone validation, sub-string/last-4 search, price history immutability, returns/cancels, concurrent offline sales of last stock unit, and hold/resume idempotency.

---

## Out of Scope (Milestone 2)

- Prepared food recipes and fryer log UI (models kept in backend, UI deferred to Phase 3)
- Multi-shop switcher, loyalty points, GST B2B tax invoice format
- Thermal Bluetooth printing (PDF and WhatsApp only)
- Regulated / age-restricted product compliance features (ask before adding)
- Dropping any database columns or permanent hard deletes
