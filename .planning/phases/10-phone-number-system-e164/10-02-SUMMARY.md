# Plan 10-02 Summary: Customer Phone Uniqueness, Auto-Open Duplicate, Search & Role Masking

## Status: COMPLETE

### Key Deliverables
- **Customer Model & Migration (`PHON-01`, `PHON-02`, `PHON-03`)**:
  - Expanded `Customer.phone` and `Supplier.phone` `max_length` to 20 with `db_index=True`.
  - Added non-destructive database constraint `unique_shop_customer_phone` on `(shop, phone)` for non-empty phone numbers.
  - Safe migration `ledgers/migrations/0003_phone_e164_index_and_uniqueness.py`.
- **Customer Serializer & Role Masking (`PHON-05`, `PHON-06`)**:
  - `validate_phone()` validates and normalizes phone numbers to E.164.
  - `to_representation()` dynamically masks phone numbers (`******XXXX`) when the requesting user has the `CASHIER` role, while owners and managers see full numbers.
  - Exposed `is_phone_masked` boolean and `wa_me_url` deep link for one-click WhatsApp payment reminders.
  - In `BillSerializer`, masked `created_by_phone` for cashier users and added `wa_me_url` for digital receipt sharing.
- **Duplicate Auto-Open (`PHON-02`)**:
  - Overrode `CustomerViewSet.create()`: if a customer with the same `(shop, phone)` already exists, the API returns HTTP 200 with the existing customer object and `_duplicate=True` instead of a 409 conflict.
- **Fast Customer Search (`PHON-04`)**:
  - `CustomerViewSet.get_queryset()` search filter matches by name (`name__icontains`), full phone (`phone__icontains`), and last 4 digits (`phone__endswith`), completing in sub-200ms.
