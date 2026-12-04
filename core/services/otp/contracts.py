"""
Data contracts for the unified OTP delivery and verification service.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class OTPSendInput:
    """
    Input contract for generating, caching, and dispatching an OTP code.
    """

    identifier: str
    channel: str
    purpose: str = "login"
    namespace: str = "otp"
    length: int = 6
    expiry_seconds: int = 300
    max_attempts: int = 5
    subject: str = "Your Verification Code"
    message: str | None = None
    template_key: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class OTPSendOutput:
    """
    Standardized output contract returned by OTP dispatch operations.
    """

    success: bool
    identifier: str
    channel: str
    purpose: str
    status: str = "failed"
    message: str = ""
    traceback: str = ""


@dataclass
class OTPVerifyInput:
    """
    Input contract for verifying an OTP code against cached state.
    """

    identifier: str
    code: str
    namespace: str = "otp"
    expiry_seconds: int = 300
    max_attempts: int = 5


@dataclass
class OTPVerifyOutput:
    """
    Standardized output contract returned by OTP verification operations.
    """

    valid: bool
    identifier: str
    message: str = ""
