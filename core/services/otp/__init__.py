"""
Domain-agnostic OTP sub-services: send, verify, and lockout.
"""

from typing import Any

from .contracts import (
    LockoutAttemptInput,
    LockoutAttemptOutput,
    OTPChannelTypes,
    OTPVerifyInput,
    OTPVerifyOutput,
    SendOTPInput,
    SendOTPOutput,
    UnlockInput,
    UnlockOutput,
)
from .service import (
    BaseOTPService,
    LockoutOTPService,
    SendOTPService,
    VerifyOTPService,
)


def get_send_otp_service(*args: Any, **kwargs: Any) -> SendOTPService:
    """
    Resolve and return a ``SendOTPService`` instance.
    """
    return SendOTPService(*args, **kwargs)


def get_verify_otp_service(*args: Any, **kwargs: Any) -> VerifyOTPService:
    """
    Resolve and return a ``VerifyOTPService`` instance.
    """
    return VerifyOTPService(*args, **kwargs)


def get_lockout_otp_service(*args: Any, **kwargs: Any) -> LockoutOTPService:
    """
    Resolve and return a ``LockoutOTPService`` instance.
    """
    return LockoutOTPService(*args, **kwargs)


__all__ = [
    "BaseOTPService",
    "LockoutAttemptInput",
    "LockoutAttemptOutput",
    "LockoutOTPService",
    "OTPChannelTypes",
    "OTPVerifyInput",
    "OTPVerifyOutput",
    "SendOTPInput",
    "SendOTPOutput",
    "SendOTPService",
    "UnlockInput",
    "UnlockOutput",
    "VerifyOTPService",
    "get_lockout_otp_service",
    "get_send_otp_service",
    "get_verify_otp_service",
]
