"""
Domain-agnostic SMS delivery service, contracts, adapters, and backends.
"""

from typing import Any

from .adapters import LoggingSMSServiceLogAdapter, SMSServiceLogAdapter
from .contracts import SMSInput, SMSOutput
from .service import BaseSMSService, MockSMSService, SMSService


def get_sms_service(*args: Any, **kwargs: Any) -> BaseSMSService:
    """Resolve and return a live or mock SMS service based on tenant ``Integration``."""
    return SMSService(*args, **kwargs)


__all__ = [
    "BaseSMSService",
    "LoggingSMSServiceLogAdapter",
    "MockSMSService",
    "SMSInput",
    "SMSOutput",
    "SMSService",
    "SMSServiceLogAdapter",
    "get_sms_service",
]
