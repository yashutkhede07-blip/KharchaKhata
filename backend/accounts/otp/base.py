from abc import ABC, abstractmethod


class BaseOTPSender(ABC):
    """
    Abstract interface for OTP delivery providers.
    """

    @abstractmethod
    def send_otp(self, destination: str, code: str, context: dict | None = None) -> bool:
        """
        Send an OTP code to an email address or mobile number.
        Returns True on success, False on failure.
        """
        pass
