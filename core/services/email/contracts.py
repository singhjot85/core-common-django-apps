"""
Data contracts for Email delivery service.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class EmailInput:
    """
    Input contract for dispatching an email message.
    """

    to: str
    subject: str = ""
    plain_body: str = ""
    html_body: str | None = None
    from_email: str | None = None
    template_key: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    tracking_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class EmailOutput:
    """
    Standardized output contract returned by email dispatch operations.
    """

    success: bool
    tracking_id: str
    backend: str
    status: str = "failed"
    message: str = ""
    traceback: str = ""
