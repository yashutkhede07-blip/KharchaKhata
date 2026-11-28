"""
common/phone.py
---------------
Central module for Indian E.164 phone number handling across Kharcha Khata.
Provides normalization, validation, masking, WhatsApp link generation,
and a logging.Filter that redacts phone numbers from application logs.
"""
import re
import logging
import urllib.parse

INDIAN_MOBILE_REGEX = re.compile(r'^[6-9]\d{9}$')

# Matches bare 10-digit or +91/91-prefixed phones in log text.
# Word boundary \b ensures we don't redact phone-like substrings in floats/decimals.
# The (?<!\.) negative lookbehind prevents matching digits that follow a decimal point.
PHONE_LOG_PATTERN = re.compile(r'(?<!\d)(?<!\.)(\+?91[\-\s]?)?[6-9]\d{9}(?!\d)')


def normalize_e164_indian_phone(raw: str) -> str:
    """
    Normalize any representation of an Indian mobile number to E.164 format
    (+91XXXXXXXXXX).

    Accepts:
      - 10-digit bare number starting with 6-9  (e.g. '9876543210')
      - 12-digit number starting with '91'       (e.g. '919876543210')
      - Already-formatted '+91XXXXXXXXXX'

    Raises ValueError if the number is invalid.
    """
    if not raw:
        raise ValueError("Phone number must not be empty.")

    # Strip all formatting characters
    cleaned = re.sub(r'[\s\-\(\)\.]', '', str(raw).strip())

    # Strip a leading '+' for uniform processing
    if cleaned.startswith('+'):
        cleaned = cleaned[1:]

    # Strip country code prefix '91' if present
    if cleaned.startswith('91') and len(cleaned) == 12:
        cleaned = cleaned[2:]
    elif cleaned.startswith('0'):
        # Strip leading zero (some users type 09876543210)
        cleaned = cleaned.lstrip('0')

    if not INDIAN_MOBILE_REGEX.match(cleaned):
        raise ValueError(
            f"Invalid Indian mobile number. Must be exactly 10 digits starting with 6-9. Got: {cleaned!r}"
        )

    return f"+91{cleaned}"


def mask_phone(phone: str) -> str:
    """
    Return a masked version of an E.164 phone number.
    Shows only the last 4 digits: '******3210'.
    """
    if not phone:
        return ""
    # Work with just digits
    digits = re.sub(r'\D', '', phone)
    if len(digits) < 4:
        return "****"
    return f"******{digits[-4:]}"


def build_wa_me_url(phone: str, message: str = "") -> str:
    """
    Build a WhatsApp wa.me deep link from a stored phone number.

    Accepts:
      - E.164 format: '+919876543210'
      - 12-digit:     '919876543210'
      - Bare 10-digit Indian number: '9876543210' (91 prepended automatically)

    Args:
        phone:   Phone number in any of the above formats
        message: Optional pre-filled message text

    Returns:
        https://wa.me/919876543210  (or with ?text=... if message is provided)
    """
    # Strip all non-digit characters (removes +, spaces, dashes)
    digits = re.sub(r'\D', '', phone)
    # Auto-prepend 91 for bare 10-digit Indian numbers
    if len(digits) == 10 and digits[0] in '6789':
        digits = f'91{digits}'
    if message:
        return f"https://wa.me/{digits}?text={urllib.parse.quote(message)}"
    return f"https://wa.me/{digits}"


class PhoneMaskingFilter(logging.Filter):
    """
    Logging filter that redacts Indian mobile phone numbers from all log
    record messages and argument strings to prevent leakage in log files,
    Sentry events, and console output.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = PHONE_LOG_PATTERN.sub('[REDACTED_PHONE]', str(record.msg))
            if record.args:
                if isinstance(record.args, dict):
                    # Redact only string values that contain phone patterns
                    record.args = {
                        k: PHONE_LOG_PATTERN.sub('[REDACTED_PHONE]', v) if isinstance(v, str) else v
                        for k, v in record.args.items()
                    }
                elif isinstance(record.args, (list, tuple)):
                    # Only redact string args; preserve numeric types for %d/%f format specifiers
                    record.args = tuple(
                        PHONE_LOG_PATTERN.sub('[REDACTED_PHONE]', a) if isinstance(a, str) else a
                        for a in record.args
                    )
                elif isinstance(record.args, str):
                    record.args = PHONE_LOG_PATTERN.sub('[REDACTED_PHONE]', record.args)
        except Exception:
            pass
        return True
