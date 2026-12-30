"""
Domain-agnostic email delivery service, contracts, and backends.
"""

from typing import Any

from .contracts import EmailAttachment, EmailInput, EmailOutput
from .service import BaseEmailService, EmailService, MockEmailService


def get_email_service(*args: Any, **kwargs: Any) -> BaseEmailService:
    """Return an email service, using a provider only when one is supplied."""
    return EmailService(*args, **kwargs)


__all__ = [
    "BaseEmailService",
    "EmailAttachment",
    "EmailInput",
    "EmailOutput",
    "EmailService",
    "MockEmailService",
    "get_email_service",
]
