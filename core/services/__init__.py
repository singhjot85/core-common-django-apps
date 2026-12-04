"""
Standalone, domain-agnostic services and getter factories for the core framework.
"""

from typing import Any

from core.services.base import BaseService, BaseServiceLogAdapter
from core.services.email import BaseEmailService, EmailService
from core.services.ocr import OCRService
from core.services.payments import BasePaymentService, PaymentService
from core.services.sms import BaseSMSService, SMSService


def get_ocr_service(*args: Any, **kwargs: Any) -> OCRService:
    """
    Resolve and return an ``OCRService`` instance for the current tenant context.
    """
    return OCRService(*args, **kwargs)


def get_email_service(*args: Any, **kwargs: Any) -> BaseEmailService:
    """
    Resolve and return a live or mock email service based on tenant ``Integration``.
    """
    return EmailService(*args, **kwargs)


def get_sms_service(*args: Any, **kwargs: Any) -> BaseSMSService:
    """
    Resolve and return a live or mock SMS service based on tenant ``Integration``.
    """
    return SMSService(*args, **kwargs)


def get_payment_service(*args: Any, **kwargs: Any) -> BasePaymentService:
    """
    Resolve and return a live or mock payment service based on tenant ``Integration``.
    """
    return PaymentService(*args, **kwargs)


__all__ = [
    "BaseService",
    "BaseServiceLogAdapter",
    "get_email_service",
    "get_ocr_service",
    "get_payment_service",
    "get_sms_service",
]
