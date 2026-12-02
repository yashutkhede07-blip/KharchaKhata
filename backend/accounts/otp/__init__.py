from django.conf import settings
from django.utils.module_loading import import_string

from accounts.otp.base import BaseOTPSender


def get_otp_sender() -> BaseOTPSender:
    """
    Dynamically load the configured pluggable OTP sender (defaults to EmailOTPSender).
    """
    backend_class = getattr(settings, 'OTP_SENDER', 'accounts.otp.email.EmailOTPSender')
    cls = import_string(backend_class)
    return cls()
