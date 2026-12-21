"""
Data contracts for Email delivery service.
"""

from dataclasses import dataclass, field
from typing import Any

from core.services.base import BaseServiceContract


@dataclass
class EmailInput(BaseServiceContract):
    """
    Describe an email recipient, rendered content, sender, and delivery metadata.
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
class EmailOutput(BaseServiceContract):
    """
    Describe whether email dispatch succeeded and its tracking and error details.
    """

    success: bool
    tracking_id: str
    # backend: str
    status: str = "failed"
    message: str = ""
    traceback: str = ""
