"""
Domain-agnostic authentication lockout and unlock-token service.
"""

from typing import Any

from .contracts import (
    AuthLockoutAttemptInput,
    AuthLockoutAttemptOutput,
    AuthUnlockInput,
    AuthUnlockOutput,
)
from .service import AuthLockoutService
from .signals import (
    post_auth_lockout,
    post_auth_unlock,
    pre_auth_lockout,
    pre_auth_unlock,
)


def get_auth_lockout_service(*args: Any, **kwargs: Any) -> AuthLockoutService:
    """
    Resolve and return an ``AuthLockoutService`` instance.
    """
    return AuthLockoutService(*args, **kwargs)


__all__ = [
    "AuthLockoutAttemptInput",
    "AuthLockoutAttemptOutput",
    "AuthLockoutService",
    "AuthUnlockInput",
    "AuthUnlockOutput",
    "get_auth_lockout_service",
    "post_auth_lockout",
    "post_auth_unlock",
    "pre_auth_lockout",
    "pre_auth_unlock",
]
