"""
Standalone, domain-agnostic services and getter factories for the core framework.
"""

from core.services.auth_lockout import get_auth_lockout_service
from core.services.base import BaseService
from core.services.billing import get_billing_service
from core.services.email import get_email_service
from core.services.logging import ServiceLogModelMixin, queue_service_log
from core.services.ocr import get_ocr_service
from core.services.otp import (
    get_lockout_otp_service,
    get_send_otp_service,
    get_verify_otp_service,
)
from core.services.payments import (
    get_payment_charge_service,
    get_payment_refund_service,
)
from core.services.registry import service_log_registry
from core.services.sms import get_sms_service

__all__ = [
    "BaseService",
    "ServiceLogModelMixin",
    "queue_service_log",
    "service_log_registry",
    "get_auth_lockout_service",
    "get_billing_service",
    "get_email_service",
    "get_lockout_otp_service",
    "get_ocr_service",
    "get_payment_charge_service",
    "get_payment_refund_service",
    "get_send_otp_service",
    "get_sms_service",
    "get_verify_otp_service",
]
