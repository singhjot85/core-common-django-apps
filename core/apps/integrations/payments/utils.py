"""
Tenant-aware payment charge and refund dispatch helpers.
"""

from decimal import Decimal
from typing import Any

from core.apps.integrations.payments import app_settings
from core.services import get_payment_charge_service, get_payment_refund_service
from core.services.payments import PaymentChargeOutput, PaymentRefundOutput


def charge_payment(
    amount: Decimal,
    currency: str | None = None,
    source: str = "default",
    backend_class: Any = None,
    log_key: str | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> PaymentChargeOutput:
    """
    Execute a charge through ``get_payment_charge_service()``.
    """
    service = (
        get_payment_charge_service(integration=integration)
        if integration is not None
        else get_payment_charge_service()
    )
    return service.charge(
        service.INPUT_CONTRACT(
            amount=amount,
            currency=currency,
            source=source,
            extra=kwargs,
        ),
        backend_class=backend_class
        if backend_class is not None
        else app_settings.BACKEND,
        default_currency=app_settings.DEFAULT_CURRENCY,
        log_key=log_key,
    )


def refund_payment(
    transaction_id: str,
    amount: Decimal | None = None,
    currency: str | None = None,
    backend_class: Any = None,
    log_key: str | None = None,
    integration: Any = None,
    **kwargs: Any,
) -> PaymentRefundOutput:
    """
    Execute a refund through ``get_payment_refund_service()``.
    """
    service = (
        get_payment_refund_service(integration=integration)
        if integration is not None
        else get_payment_refund_service()
    )
    return service.refund(
        service.INPUT_CONTRACT(
            transaction_id=transaction_id,
            amount=amount,
            currency=currency,
            extra=kwargs,
        ),
        backend_class=backend_class
        if backend_class is not None
        else app_settings.BACKEND,
        default_currency=app_settings.DEFAULT_CURRENCY,
        log_key=log_key,
    )
