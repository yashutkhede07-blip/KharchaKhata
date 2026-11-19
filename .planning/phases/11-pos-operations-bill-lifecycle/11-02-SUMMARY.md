# Plan 11-02 Summary: REST API Endpoints for Held Bills, Cancel Bill, Reprint, WhatsApp Resend & Cashier Discount Limits

## Status: COMPLETE

### Key Deliverables
- **Serializers (`billing/serializers.py`)**:
  - `BillItemSerializer` & `BillItemInputSerializer`: added line-item discount inputs (`discount_paise`, `discount_percent`, `discount_reason`).
  - `BillSerializer`: added cancellation metadata (`cancelled_at`, `cancelled_by`, `cancellation_reason`), `reprint_count`, `resend_count`, and `wa_me_url`.
  - `CancelBillInputSerializer`: validates `owner_pin` and non-empty `reason`.
  - `HeldBillSerializer` & `CreateHeldBillInputSerializer`: serialize parked carts without stock impact.
- **ViewSets & Custom Actions (`billing/views.py`)**:
  - `HeldBillViewSet`:
    - Full CRUD for parked carts.
    - `@action resume`: returns cart data and removes held bill from database, logging `BILL_RESUMED`.
  - `BillViewSet` Enhancements:
    - In `create`: validates cashier line and bill discounts against `shop.max_cashier_discount_percent` (10%) and `shop.max_cashier_discount_paise` (₹50). Rejects with HTTP 403 if exceeded without valid `owner_pin`.
    - `@action cancel`: invokes `BillingService.cancel_bill_atomic` with PIN and reason verification.
    - `@action reprint`: increments `reprint_count` and logs `BILL_REPRINTED`.
    - `@action resend-whatsapp`: increments `resend_count`, logs `BILL_RESENT`, and returns formatted `whatsapp_url`.
- **URL Routing (`billing/urls.py`)**:
  - Registered router endpoint `/api/billing/held-bills/`.
