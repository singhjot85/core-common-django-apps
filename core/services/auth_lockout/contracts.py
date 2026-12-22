"""
Data contracts for the domain-agnostic authentication lockout service.

Contracts act as mini-serializers: field hooks normalize values on init and
assignment so ``AuthLockoutService`` can trust contract data directly.
"""

from dataclasses import dataclass
from typing import Any

from phonenumber_field.phonenumber import to_python

from core.services.base import BaseServiceContract


def normalize_auth_identifier(value: Any) -> str:
    """
    Normalize a username, email, or phone identifier to canonical form.

    Valid phone numbers without ``"@"`` are converted to E.164; all other
    values are stripped and lowercased.
    """
    raw = (str(value) if value is not None else "").strip()
    if not raw:
        return ""
    if "@" not in raw:
        phone = to_python(raw)
        if phone and phone.is_valid():
            return phone.as_e164
    return raw.lower()


@dataclass
class AuthLockoutAttemptInput(BaseServiceContract):
    """
    Input contract for recording a failed password/authentication attempt.

    Attributes:
        identifier (str): Normalized username, email, or phone number.
        namespace (str, optional): Cache namespace prefix. Defaults to ``"auth"``.
        max_attempts (int, optional): Failures allowed before lockout. Defaults to 5.
        attempt_timeout (int, optional): Attempt counter TTL in seconds. Defaults to 300.
        lockout_timeout (int, optional): Lockout flag and unlock token TTL in seconds.
            Defaults to 86400.
        reference_id (str, optional): Correlation ID generated when empty.
    """

    identifier: str
    namespace: str = "auth"
    max_attempts: int = 5
    attempt_timeout: int = 300
    lockout_timeout: int = 86400
    reference_id: str = ""

    def _clean_identifier(self, value: Any) -> str:
        """Normalize ``identifier`` on initialization and assignment."""
        return normalize_auth_identifier(value)

    def _clean_namespace(self, value: str) -> str:
        """Strip whitespace from ``namespace`` and default empty values to ``"auth"``."""
        return (value or "auth").strip()


@dataclass
class AuthLockoutAttemptOutput(BaseServiceContract):
    """
    Output contract returned after recording a failed attempt or locking a target.

    Note: ``unlock_token`` is returned to the caller for delivery, but is
    stripped before queuing logs.
    """

    remaining_attempts: int
    is_locked: bool
    reference_id: str = ""
    event: str = ""
    unlock_token: str | None = None


@dataclass
class AuthUnlockInput(BaseServiceContract):
    """
    Input contract for verifying a one-time unlock token and clearing lockout cache.
    """

    token: str
    namespace: str = "auth"
    reference_id: str = ""

    def _clean_token(self, value: Any) -> str:
        """Strip surrounding whitespace from the unlock token."""
        return (str(value) if value is not None else "").strip()

    def _clean_namespace(self, value: str) -> str:
        """Strip whitespace from ``namespace`` and default empty values to ``"auth"``."""
        return (value or "auth").strip()


@dataclass
class AuthUnlockOutput(BaseServiceContract):
    """
    Output contract returned after an unlock attempt.
    """

    success: bool
    message: str
    identifier: str = ""
    reference_id: str = ""
    event: str = ""
