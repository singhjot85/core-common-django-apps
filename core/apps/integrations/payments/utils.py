"""
Tenant-aware payment charge and refund dispatch helpers.
"""

from decimal import Decimal
from typing import Any

from core.apps.integrations.payments import app_settings
from core.apps.integrations.payments.adapters import IntegrationPaymentServiceLogAdapter
from core.services import get_payment_service
from core.services.payments import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)


def charge_payment(
    amount: Decimal,
    currency: str | None = None,
    source: str = "default",
    integration: Any = None,
    **kwargs: Any,
) -> PaymentChargeOutput:
    """
    Execute a charge through ``core.services.get_payment_service`` and queue audit logging.
    """
    service = (
        get_payment_service(integration=integration)
        if integration is not None
        else get_payment_service()
    )
    return service.charge(
        PaymentChargeInput(
            amount=amount,
            currency=currency,
            source=source,
            extra=kwargs,
        ),
        backend_class=app_settings.BACKEND,
        default_currency=app_settings.DEFAULT_CURRENCY,
        log_adapter=IntegrationPaymentServiceLogAdapter(),
    )


def refund_payment(
    transaction_id: str,
    amount: Decimal | None = None,
    currency: str | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> PaymentRefundOutput:
    """
    Execute a refund through ``core.services.get_payment_service`` and queue audit logging.
    """
    service = (
        get_payment_service(integration=integration)
        if integration is not None
        else get_payment_service()
    )
    return service.refund(
        PaymentRefundInput(
            transaction_id=transaction_id,
            amount=amount,
            currency=currency,
            extra=kwargs,
        ),
        backend_class=app_settings.BACKEND,
        default_currency=app_settings.DEFAULT_CURRENCY,
        log_adapter=IntegrationPaymentServiceLogAdapter(),
    )
