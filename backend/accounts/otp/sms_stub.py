import logging
from accounts.otp.base import BaseOTPSender

logger = logging.getLogger(__name__)


class SMSOTPSender(BaseOTPSender):
    """
    Stub SMS OTP sender preserved for future SMS provider integration.
    No SMS messages are dispatched in this phase.
    """

    def send_otp(self, destination: str, code: str, context: dict | None = None) -> bool:
        logger.info("SMSOTPSender stub invoked for %s (SMS disabled in current phase)", destination)
        return False
