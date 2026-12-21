"""
Domain-agnostic unified OTP generation, delivery routing, and verification.
"""

from typing import Any

from .contracts import OTPSendInput, OTPSendOutput, OTPVerifyInput, OTPVerifyOutput
from .service import OTPService


def get_otp_service(*args: Any, **kwargs: Any) -> OTPService:
    """Resolve and return an ``OTPService`` instance."""
    return OTPService(*args, **kwargs)


__all__ = [
    "OTPSendInput",
    "OTPSendOutput",
    "OTPService",
    "OTPVerifyInput",
    "OTPVerifyOutput",
    "get_otp_service",
]
