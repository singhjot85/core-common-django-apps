"""
Domain-agnostic unified OTP generation, delivery routing, verification, and log adapters.
"""

from typing import Any

from .adapters import LoggingOTPServiceLogAdapter, OTPServiceLogAdapter
from .contracts import OTPSendInput, OTPSendOutput, OTPVerifyInput, OTPVerifyOutput
from .service import OTPService


def get_otp_service(*args: Any, **kwargs: Any) -> OTPService:
    """Resolve and return an ``OTPService`` instance."""
    return OTPService(*args, **kwargs)


__all__ = [
    "LoggingOTPServiceLogAdapter",
    "OTPSendInput",
    "OTPSendOutput",
    "OTPService",
    "OTPServiceLogAdapter",
    "OTPVerifyInput",
    "OTPVerifyOutput",
    "get_otp_service",
]
