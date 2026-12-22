"""
Domain-agnostic payment services: charge and refund.
"""

from typing import Any

from .contracts import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)
from .service import (
    BasePaymentService,
    MockPaymentChargeService,
    MockPaymentRefundService,
    PaymentChargeService,
    PaymentRefundService,
)


def get_payment_charge_service(*args: Any, **kwargs: Any) -> PaymentChargeService:
    """
    Resolve and return a ``PaymentChargeService`` instance.
    """
    return PaymentChargeService(*args, **kwargs)


def get_payment_refund_service(*args: Any, **kwargs: Any) -> PaymentRefundService:
    """
    Resolve and return a ``PaymentRefundService`` instance.
    """
    return PaymentRefundService(*args, **kwargs)


__all__ = [
    "BasePaymentService",
    "MockPaymentChargeService",
    "MockPaymentRefundService",
    "PaymentChargeInput",
    "PaymentChargeOutput",
    "PaymentChargeService",
    "PaymentRefundInput",
    "PaymentRefundOutput",
    "PaymentRefundService",
    "get_payment_charge_service",
    "get_payment_refund_service",
]
