# Phase 10: Phone Number System & E.164 Identity — Research & Analysis

## Context & Objectives
Phase 10 standardizes phone number handling across the entire SmokerKhata platform (backend, offline database, and frontend PWA).
The platform targets Indian retail shop owners and staff, where mobile numbers are the primary identifier for customers, suppliers, staff, and authentication.

## Requirements
- **PHON-01**: Standard E.164 format (`+91XXXXXXXXXX`) stored across User, Customer, Supplier, Staff, and OTP models. Client accepts 10 digits and automatically adds `+91`.
- **PHON-02**: Client and server validation ensuring exactly 10 digits starting with digits 6 through 9.
- **PHON-03**: Unique customer phone per shop. Entering an existing phone opens the existing customer profile instead of creating a duplicate record.
- **PHON-04**: Fast customer search by full phone, last 4 digits, or name with < 2s response time.
- **PHON-05**: Role-based phone masking: cashiers see `******1234`, shop owners see full phone. All application logs mask phone numbers.
- **PHON-06**: WhatsApp reminder and bill sharing links use `wa.me` links constructed from the stored E.164 number.
- **PHON-07**: OTP policy: 5-minute expiry, max 3 attempts, followed by a 15-minute lockout.

## Technical Architecture & Findings

### 1. E.164 Normalization & Validation Helper
Create `backend/common/phone.py` with standard functions:
- `normalize_indian_phone(phone: str) -> str`:
  - Strips spaces, hyphens, parentheses, and leading zeros.
  - If starts with `+91`, verifies 10 trailing digits.
  - If starts with `91` (12 digits), prefixes `+`.
  - If 10 digits, prefixes `+91`.
  - Validates `^[6-9]\d{9}$` on the 10-digit mobile portion.
- `mask_phone(phone: str) -> str`:
  - Returns `******` + last 4 digits (e.g. `******4321`).
- `get_wa_me_link(phone: str, message: str = "") -> str`:
  - Strips `+` from E.164 (`91XXXXXXXXXX`) and appends URL-encoded message query:
    `https://wa.me/91XXXXXXXXXX?text=...`

### 2. OTP Policy Hardening
In `accounts/views.py`:
- `OTP_LOCKOUT_SECONDS = 900` (15 minutes).
- Cache key: `f"otp_lockout_{phone}"`.
- When an OTP fails 3 times, set lockout flag with a 15-minute TTL.
- Reject new OTP generation and verification during the lockout window with HTTP 429.

### 3. Customer Uniqueness & Duplicate Auto-Open
- `Customer` model gets a `UniqueConstraint(fields=['shop', 'phone'], condition=~models.Q(phone=''), name='unique_shop_customer_phone')`.
- In `CustomerViewSet.create()`:
  - Before raising integrity or validation error, check if an existing customer with this `shop` and `phone` already exists.
  - If found, return HTTP 200 with the existing customer serialized object and an `is_existing: True` flag.

### 4. Fast Sub-2s Customer Search
- Index `Customer.phone` and `Customer.name`.
- Filter query: `Q(name__icontains=search) | Q(phone__icontains=search) | Q(phone__endswith=search)`.
- Using indexed fields ensures queries execute in under 100ms even with tens of thousands of customer records.

### 5. Role-Based Visibility
- In serializers (`CustomerSerializer`, `SupplierSerializer`, `BillSerializer`):
  - Check `request.user` role in the shop:
    - If Owner or Manager: return full E.164 phone.
    - If Cashier: return masked phone `******1234`.
  - Add helper field `is_phone_masked: bool`.

### 6. Log Masking
- Add a custom `PhoneMaskingFilter(logging.Filter)` in `smokerkhata/settings.py` that intercepts all log record messages and masks phone numbers matching `(\+?91[\-\s]?)?[6-9]\d{9}`.
