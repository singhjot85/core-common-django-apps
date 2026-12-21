"""
Domain-agnostic payment processing service, contracts, and backends.
"""

from typing import Any

from .contracts import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)
from .service import BasePaymentService, MockPaymentService, PaymentService


def get_payment_service(*args: Any, **kwargs: Any) -> BasePaymentService:
    """Return a payment service, using a provider only when one is supplied."""
    return PaymentService(*args, **kwargs)


__all__ = [
    "BasePaymentService",
    "MockPaymentService",
    "PaymentChargeInput",
    "PaymentChargeOutput",
    "PaymentRefundInput",
    "PaymentRefundOutput",
    "PaymentService",
    "get_payment_service",
]
