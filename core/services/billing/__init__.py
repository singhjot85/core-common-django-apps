"""
Export the billing orchestration service getter and public contracts.
"""

from typing import Any

from core.services.billing.contracts import (
    DEFAULT_ATTACH_PDF_MAX_BYTES,
    BillingDeliveryOptions,
    BillingDeliveryResult,
    BillingDocumentResult,
    BillingHooks,
    BillingInput,
    BillingOutput,
    BillingRecipient,
)
from core.services.billing.service import (
    BaseBillingService,
    BillingService,
    MockBillingService,
)


def get_billing_service(*args: Any, **kwargs: Any) -> BaseBillingService:
    """
    Instantiate and return the billing orchestration service.
    """
    return BillingService(*args, **kwargs)


__all__ = [
    "BaseBillingService",
    "BillingDeliveryOptions",
    "BillingDeliveryResult",
    "BillingDocumentResult",
    "BillingHooks",
    "BillingInput",
    "BillingOutput",
    "BillingRecipient",
    "BillingService",
    "DEFAULT_ATTACH_PDF_MAX_BYTES",
    "MockBillingService",
    "get_billing_service",
]
