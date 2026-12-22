"""
Data contracts for the Payment processing service.

Contracts act as mini-serializers: field hooks normalize values on init and
assignment, and ``_normalize_amount`` ensures ``Decimal`` values serialize
safely to JSON for Celery service logs.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from core.services.base import BaseServiceContract


@dataclass
class PaymentChargeInput(BaseServiceContract):
    """
    Input contract for authorizing and capturing a payment charge.
    """

    amount: Decimal
    currency: str | None = None
    source: str = "default"
    reference_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def _clean_currency(self, value: str | None) -> str | None:
        """Strip whitespace and uppercase ISO currency codes."""
        if value is None:
            return None
        cleaned = str(value).strip().upper()
        return cleaned or None

    def _clean_source(self, value: str) -> str:
        """Strip whitespace from payment source identifier."""
        return (str(value) if value is not None else "default").strip() or "default"

    def _normalize_amount(self, value: Decimal | None) -> str | None:
        """Serialize ``Decimal`` amounts as strings for JSON-safe logging."""
        return str(value) if value is not None else None


@dataclass
class PaymentChargeOutput(BaseServiceContract):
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
    reference_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class PaymentRefundInput(BaseServiceContract):
    """
    Input contract for refunding a prior payment transaction.
    """

    transaction_id: str
    amount: Decimal | None = None
    currency: str | None = None
    reference_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def _clean_transaction_id(self, value: str) -> str:
        """Strip whitespace from ``transaction_id``."""
        return (str(value) if value is not None else "").strip()

    def _clean_currency(self, value: str | None) -> str | None:
        """Strip whitespace and uppercase ISO currency codes."""
        if value is None:
            return None
        cleaned = str(value).strip().upper()
        return cleaned or None

    def _normalize_amount(self, value: Decimal | None) -> str | None:
        """Serialize ``Decimal`` amounts as strings for JSON-safe logging."""
        return str(value) if value is not None else None


@dataclass
class PaymentRefundOutput(BaseServiceContract):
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
    reference_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)
