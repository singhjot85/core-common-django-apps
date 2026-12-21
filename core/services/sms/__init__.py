"""
Domain-agnostic SMS delivery service, contracts, and backends.
"""

from typing import Any

from .contracts import SMSInput, SMSOutput
from .service import BaseSMSService, MockSMSService, SMSService


def get_sms_service(*args: Any, **kwargs: Any) -> BaseSMSService:
    """Return an SMS service, using a provider only when one is supplied."""
    return SMSService(*args, **kwargs)


__all__ = [
    "BaseSMSService",
    "MockSMSService",
    "SMSInput",
    "SMSOutput",
    "SMSService",
    "get_sms_service",
]
