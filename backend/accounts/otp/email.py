import logging
from django.conf import settings
from django.core.mail import send_mail
from accounts.otp.base import BaseOTPSender

logger = logging.getLogger(__name__)


class EmailOTPSender(BaseOTPSender):
    """
    Pluggable OTP sender using Django's email backend.
    Supports SMTP settings from env (Brevo, Resend, Console for testing).
    """

    def send_otp(self, destination: str, code: str, context: dict | None = None) -> bool:
        subject = f"{code} is your Kharcha Khata verification code"
        app_name = getattr(settings, 'APP_NAME', 'Kharcha Khata')
        message = (
            f"Your one-time verification code for {app_name} is: {code}\n\n"
            f"This code will expire in 5 minutes.\n"
            f"If you did not request this code, please ignore this email."
        )
        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@kharchakhata.com')

        try:
            send_mail(
                subject=subject,
                message=message,
                from_email=from_email,
                recipient_list=[destination],
                fail_silently=False,
            )
            logger.info("Sent email OTP to %s", destination)
            return True
        except Exception:
            logger.exception("Failed to send email OTP to %s", destination)
            # In testing/dev environments or when console backend is not set, log and continue
            return False
