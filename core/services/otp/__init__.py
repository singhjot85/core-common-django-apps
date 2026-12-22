"""
Domain-agnostic OTP sub-services: send, verify (pending), and lockout.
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
from .service import BaseOTPService, LockoutOTPService, SendOTPService


def get_send_otp_service(*args: Any, **kwargs: Any) -> SendOTPService:
    """
    Resolve and return a ``SendOTPService`` instance.
    """
    return SendOTPService(*args, **kwargs)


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
    "get_lockout_otp_service",
    "get_send_otp_service",
]
