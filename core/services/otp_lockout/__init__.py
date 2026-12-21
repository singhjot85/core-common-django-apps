"""
Domain-agnostic OTP and authentication attempt lockout service.
"""

from typing import Any

from .contracts import (
    LockoutAttemptInput,
    LockoutAttemptOutput,
    LockoutTargetSpec,
    UnlockInput,
    UnlockOutput,
)
from .service import OTPLockoutService


def get_otp_lockout_service(*args: Any, **kwargs: Any) -> OTPLockoutService:
    """Resolve and return an ``OTPLockoutService`` instance."""
    return OTPLockoutService(*args, **kwargs)


__all__ = [
    "LockoutAttemptInput",
    "LockoutAttemptOutput",
    "LockoutTargetSpec",
    "OTPLockoutService",
    "UnlockInput",
    "UnlockOutput",
    "get_otp_lockout_service",
]
