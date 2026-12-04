"""
Data contracts for the domain-agnostic OTP/auth lockout service.
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class LockoutTargetSpec:
    """
    Caller-supplied model configuration describing which model & field to lock/unlock.
    """

    model_name: str
    lookup_fields: tuple[str, ...] = ("username__iexact", "email__iexact")
    lock_field: str = "is_active"
    lock_value: Any = False
    unlock_value: Any = True
    identifier_fields: tuple[str, ...] = ("username", "email", "phone_number")
    email_field: str = "email"


@dataclass
class LockoutAttemptInput:
    """
    Input contract for recording a failed verification/authentication attempt.
    """

    identifier: str
    namespace: str = "auth"
    max_attempts: int = 5
    attempt_timeout: int = 300
    lockout_timeout: int = 86400
    target: LockoutTargetSpec | None = None
    otp_namespace: str | None = "users_otp"


@dataclass
class LockoutAttemptOutput:
    """
    Standardized output contract returned after recording a failed attempt.
    """

    remaining_attempts: int
    is_locked: bool
    locked_record_pk: str | None = None
    unlock_token: str | None = None
    target_email: str | None = None


@dataclass
class UnlockInput:
    """
    Input contract for verifying a one-time unlock token and unlocking a target model.
    """

    token: str
    target: LockoutTargetSpec | None = None
    namespace: str = "auth"


@dataclass
class UnlockOutput:
    """
    Standardized output contract returned after an unlock attempt.
    """

    success: bool
    message: str
    unlocked_record_pk: str | None = None
