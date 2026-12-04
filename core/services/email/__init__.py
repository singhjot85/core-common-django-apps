"""
Domain-agnostic Email delivery service, contracts, adapters, and backends.
"""

from .adapters import EmailServiceLogAdapter, LoggingEmailServiceLogAdapter
from .contracts import EmailInput, EmailOutput
from .service import BaseEmailService, EmailService, MockEmailService

__all__ = [
    "BaseEmailService",
    "EmailInput",
    "EmailOutput",
    "EmailService",
    "EmailServiceLogAdapter",
    "LoggingEmailServiceLogAdapter",
    "MockEmailService",
]
