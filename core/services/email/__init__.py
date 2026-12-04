"""
Domain-agnostic Email delivery service, contracts, adapters, and backends.
"""

from typing import Any

from .adapters import EmailServiceLogAdapter, LoggingEmailServiceLogAdapter
from .contracts import EmailInput, EmailOutput
from .service import BaseEmailService, EmailService, MockEmailService


def get_email_service(*args: Any, **kwargs: Any) -> BaseEmailService:
    """Resolve and return a live or mock email service based on tenant ``Integration``."""
    return EmailService(*args, **kwargs)


__all__ = [
    "BaseEmailService",
    "EmailInput",
    "EmailOutput",
    "EmailService",
    "EmailServiceLogAdapter",
    "LoggingEmailServiceLogAdapter",
    "MockEmailService",
    "get_email_service",
]
