"""
Data contracts for Payment processing service.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any


@dataclass
class PaymentChargeInput:
    """
    Input contract for authorizing and capturing a payment charge.
    """

    amount: Decimal
    currency: str | None = None
    source: str = "default"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentChargeOutput:
    """
    Standardized output contract returned by payment charge operations.
    """

    success: bool
    transaction_id: str = ""
    amount: str = ""
    currency: str = "USD"
    gateway: str = ""
    status: str = "failed"
    message: str = ""
    traceback: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentRefundInput:
    """
    Input contract for refunding a prior payment transaction.
    """

    transaction_id: str
    amount: Decimal | None = None
    currency: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentRefundOutput:
    """
    Standardized output contract returned by payment refund operations.
    """

    success: bool
    refund_id: str = ""
    transaction_id: str = ""
    amount: str = ""
    currency: str = "USD"
    gateway: str = ""
    status: str = "failed"
    message: str = ""
    traceback: str = ""
    details: dict[str, Any] = field(default_factory=dict)
