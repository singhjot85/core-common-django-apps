"""
Data contracts for SMS delivery service.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SMSInput:
    """
    Input contract for dispatching an SMS message.
    """

    to: str
    message: str = ""
    template_key: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    tracking_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class SMSOutput:
    """
    Standardized output contract returned by SMS dispatch operations.
    """

    success: bool
    tracking_id: str
    backend: str
    status: str = "failed"
    message: str = ""
    traceback: str = ""
