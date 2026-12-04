"""
Domain-agnostic Payment processing service, contracts, adapters, and backends.
"""

from typing import Any

from .adapters import LoggingPaymentServiceLogAdapter, PaymentServiceLogAdapter
from .contracts import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)
from .service import BasePaymentService, MockPaymentService, PaymentService


def get_payment_service(*args: Any, **kwargs: Any) -> BasePaymentService:
    """Resolve and return a live or mock payment service based on tenant ``Integration``."""
    return PaymentService(*args, **kwargs)


__all__ = [
    "BasePaymentService",
    "LoggingPaymentServiceLogAdapter",
    "MockPaymentService",
    "PaymentChargeInput",
    "PaymentChargeOutput",
    "PaymentRefundInput",
    "PaymentRefundOutput",
    "PaymentService",
    "PaymentServiceLogAdapter",
    "get_payment_service",
]
