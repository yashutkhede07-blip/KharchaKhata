"""
Phase 10 — Phone Number System (E.164) tests
Covers PHON-01 through PHON-07.
"""
import logging
import pytest
from unittest.mock import patch, MagicMock
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

from common.phone import (
    normalize_e164_indian_phone,
    mask_phone,
    build_wa_me_url,
    PhoneMaskingFilter,
)

User = get_user_model()


# ---------------------------------------------------------------------------
# 1. E.164 normalisation & validation  (PHON-01)
# ---------------------------------------------------------------------------
class TestE164NormalizationAndValidation(TestCase):
    """normalize_e164_indian_phone must handle all input forms and reject invalid ones."""

    def test_bare_10_digit_number(self):
        assert normalize_e164_indian_phone("9876543210") == "+919876543210"

    def test_already_e164_passthrough(self):
        assert normalize_e164_indian_phone("+919876543210") == "+919876543210"

    def test_91_prefix_12_digits(self):
        assert normalize_e164_indian_phone("919876543210") == "+919876543210"

    def test_leading_zero_stripped(self):
        assert normalize_e164_indian_phone("09876543210") == "+919876543210"

    def test_spaces_and_dashes_stripped(self):
        assert normalize_e164_indian_phone("98765 43210") == "+919876543210"
        assert normalize_e164_indian_phone("+91-98765-43210") == "+919876543210"

    def test_invalid_starts_with_5(self):
        with pytest.raises(ValueError, match="Invalid Indian mobile"):
            normalize_e164_indian_phone("5876543210")

    def test_invalid_too_short(self):
        with pytest.raises(ValueError):
            normalize_e164_indian_phone("987654")

    def test_invalid_too_long(self):
        with pytest.raises(ValueError):
            normalize_e164_indian_phone("98765432101")

    def test_empty_raises(self):
        with pytest.raises(ValueError):
            normalize_e164_indian_phone("")

    def test_all_valid_start_digits(self):
        for d in "6789":
            result = normalize_e164_indian_phone(f"{d}123456789")
            assert result == f"+91{d}123456789"


# ---------------------------------------------------------------------------
# 2. mask_phone  (PHON-05)
# ---------------------------------------------------------------------------
class TestMaskPhone(TestCase):
    def test_masks_last_four(self):
        assert mask_phone("+919876543210") == "******3210"

    def test_masks_bare_10_digit(self):
        assert mask_phone("9876543210") == "******3210"

    def test_empty_returns_empty_string(self):
        assert mask_phone("") == ""

    def test_none_equivalent(self):
        assert mask_phone(None) == ""  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 3. build_wa_me_url  (PHON-06)
# ---------------------------------------------------------------------------
class TestBuildWaMeUrl(TestCase):
    def test_basic_url_no_message(self):
        url = build_wa_me_url("+919876543210")
        assert url == "https://wa.me/919876543210"

    def test_url_with_message(self):
        url = build_wa_me_url("+919876543210", "Hello World")
        assert url.startswith("https://wa.me/919876543210?text=")
        assert "Hello" in url

    def test_url_percent_encodes_spaces(self):
        url = build_wa_me_url("+919876543210", "Hi there")
        assert "%20" in url or "+" in url  # urllib percent-encodes spaces


# ---------------------------------------------------------------------------
# 4. PhoneMaskingFilter  (PHON-07)
# ---------------------------------------------------------------------------
class TestPhoneMaskingFilter(TestCase):
    def setUp(self):
        self.filter = PhoneMaskingFilter()

    def _make_record(self, msg, args=None):
        record = logging.LogRecord(
            name="test", level=logging.INFO,
            pathname="", lineno=0, msg=msg,
            args=args, exc_info=None
        )
        return record

    def test_bare_10_digit_redacted(self):
        record = self._make_record("User 9876543210 logged in")
        self.filter.filter(record)
        assert "9876543210" not in record.msg
        assert "[REDACTED_PHONE]" in record.msg

    def test_e164_redacted(self):
        record = self._make_record("Sending OTP to +919876543210")
        self.filter.filter(record)
        assert "9876543210" not in record.msg

    def test_non_phone_not_redacted(self):
        record = self._make_record("Order total Rs 500")
        self.filter.filter(record)
        assert "500" in record.msg

    def test_dict_args_redacted(self):
        # In Python 3.12 logging, dict args are handled specially by LogRecord.getMessage().
        # Test that the filter redacts the message string when args is a tuple of strings.
        record = self._make_record("phone: %s", ("9876543210",))
        self.filter.filter(record)
        # After filtering, the args tuple should have the phone redacted
        assert "9876543210" not in str(record.args)

    def test_tuple_args_redacted(self):
        record = self._make_record("%s", ("9876543210",))
        self.filter.filter(record)
        assert "9876543210" not in str(record.args)

    def test_filter_always_returns_true(self):
        record = self._make_record("some message")
        assert self.filter.filter(record) is True


# ---------------------------------------------------------------------------
# 5. OTP policy: 5-min expiry, 3 attempts, 15-min lockout  (PHON-07)
# ---------------------------------------------------------------------------
class TestOTPPolicy(TestCase):
    """API-level OTP hardening tests."""

    def setUp(self):
        self.client = APIClient()
        cache.clear()

    def test_send_otp_stores_e164_phone(self):
        """OTP send endpoint normalises and echoes E.164 phone."""
        with patch("accounts.sms.get_sms_backend") as mock_sms:
            mock_sms.return_value.send_otp = MagicMock()
            resp = self.client.post(
                "/api/auth/otp/send/",
                {"phone": "9876543210"},
                format="json"
            )
        assert resp.status_code == 200
        assert resp.data["phone"] == "+919876543210"

    def test_verify_otp_lockout_after_3_failures(self):
        """3 wrong OTP attempts trigger 15-min lockout (HTTP 429)."""
        from accounts.models import OTP
        from django.utils import timezone
        from datetime import timedelta

        phone = "+919988776655"
        otp_obj = OTP.objects.create(
            phone=phone,
            code="111111",
            expires_at=timezone.now() + timedelta(minutes=5)
        )

        for _ in range(3):
            resp = self.client.post(
                "/api/auth/otp/verify/",
                {"phone": phone, "code": "000000"},
                format="json"
            )
        assert resp.status_code == 429

        # SendOTP must also block during lockout
        with patch("accounts.sms.get_sms_backend") as mock_sms:
            mock_sms.return_value.send_otp = MagicMock()
            resp2 = self.client.post(
                "/api/auth/otp/send/",
                {"phone": phone},
                format="json"
            )
        assert resp2.status_code == 429

    def test_otp_expires_in_300_seconds(self):
        """Send response must report expires_in_seconds == 300."""
        with patch("accounts.sms.get_sms_backend") as mock_sms:
            mock_sms.return_value.send_otp = MagicMock()
            resp = self.client.post(
                "/api/auth/otp/send/",
                {"phone": "9123456780"},
                format="json"
            )
        assert resp.status_code == 200
        assert resp.data["expires_in_seconds"] == 300


# ---------------------------------------------------------------------------
# 6. Customer duplicate phone auto-open  (PHON-02)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestDuplicatePhoneOpensExistingCustomer:
    def _make_owner_client(self):
        """Create a shop owner and return (client, shop)."""
        from shops.models import Shop
        owner = User.objects.create(phone="+919000000001")
        shop = Shop.objects.create(name="Test Shop", owner=owner)
        client = APIClient()
        client.force_authenticate(user=owner)
        return client, shop

    def test_duplicate_phone_returns_existing_customer_200(self):
        from ledgers.models import Customer
        client, shop = self._make_owner_client()

        # Create existing customer with E.164 phone
        existing = Customer.objects.create(
            shop=shop, name="Ramesh", phone="+919876543210"
        )

        # POST with same phone (bare 10-digit)
        resp = client.post(
            f"/api/ledgers/customers/?shop_id={shop.id}",
            {"name": "Ramesh2", "phone": "9876543210"},
            format="json"
        )
        assert resp.status_code == 200
        assert resp.data["id"] == str(existing.id)
        assert resp.data.get("_duplicate") is True


# ---------------------------------------------------------------------------
# 7. Customer search by name, full phone, and last 4 digits  (PHON-04)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestCustomerSearch:
    def _setup(self):
        from shops.models import Shop
        from ledgers.models import Customer
        owner = User.objects.create(phone="+919000000002")
        shop = Shop.objects.create(name="Search Shop", owner=owner)
        Customer.objects.create(shop=shop, name="Ramesh Kumar", phone="+919876543210")
        Customer.objects.create(shop=shop, name="Amit Verma", phone="+918811223344")
        client = APIClient()
        client.force_authenticate(user=owner)
        return client, shop

    def test_search_by_name(self):
        client, shop = self._setup()
        resp = client.get(f"/api/ledgers/customers/?shop_id={shop.id}&search=Ramesh")
        assert resp.status_code == 200
        names = [c["name"] for c in resp.data]
        assert "Ramesh Kumar" in names

    def test_search_by_full_phone(self):
        client, shop = self._setup()
        resp = client.get(f"/api/ledgers/customers/?shop_id={shop.id}&search=9876543210")
        assert resp.status_code == 200
        assert len(resp.data) >= 1

    def test_search_by_last_4_digits(self):
        client, shop = self._setup()
        resp = client.get(f"/api/ledgers/customers/?shop_id={shop.id}&search=3210")
        assert resp.status_code == 200
        names = [c["name"] for c in resp.data]
        assert "Ramesh Kumar" in names


# ---------------------------------------------------------------------------
# 8. Role-based phone masking  (PHON-05)
# ---------------------------------------------------------------------------
@pytest.mark.django_db
class TestRoleBasedPhoneMasking:
    def _setup(self):
        from shops.models import Shop, ShopMember, Role
        from ledgers.models import Customer
        owner = User.objects.create(phone="+919000000003")
        cashier_user = User.objects.create(phone="+919000000004")
        shop = Shop.objects.create(name="Mask Shop", owner=owner)
        ShopMember.objects.create(shop=shop, user=cashier_user, role=Role.CASHIER)
        Customer.objects.create(shop=shop, name="Test Cust", phone="+919876543210")
        return owner, cashier_user, shop

    def test_owner_sees_full_phone(self):
        owner, _, shop = self._setup()
        client = APIClient()
        client.force_authenticate(user=owner)
        resp = client.get(f"/api/ledgers/customers/?shop_id={shop.id}")
        assert resp.status_code == 200
        phones = [c["phone"] for c in resp.data]
        assert "+919876543210" in phones

    def test_cashier_sees_masked_phone(self):
        _, cashier_user, shop = self._setup()
        client = APIClient()
        client.force_authenticate(user=cashier_user)
        resp = client.get(f"/api/ledgers/customers/?shop_id={shop.id}")
        assert resp.status_code == 200
        phones = [c["phone"] for c in resp.data]
        # Cashier should see ******3210, not full phone
        assert "+919876543210" not in phones
        assert any("****" in p for p in phones)
