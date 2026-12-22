"""
Payment charge service supporting caller-selected gateway backends and mock mode.
"""

import dataclasses
import logging
import traceback
import uuid
from typing import Any

from core.services.logging import queue_service_log
from core.services.payments.contracts import PaymentChargeInput, PaymentChargeOutput
from core.services.payments.service.base import BasePaymentService

LOGGER = logging.getLogger(__name__)


class PaymentChargeService(BasePaymentService):
    """
    Authorize and capture payment charges through a caller-selected backend.
    """

    service_label = "CorePaymentChargeService"
    INPUT_CONTRACT = PaymentChargeInput
    OUTPUT_CONTRACT = PaymentChargeOutput

    def charge(
        self,
        input_data: PaymentChargeInput,
        *,
        backend_class: Any = None,
        default_currency: str = "USD",
        log_key: str | None = None,
    ) -> PaymentChargeOutput:
        """
        Execute a payment charge and queue its redacted result when configured.

        Side effects:
        - Calls ``backend.charge(...)`` on the selected payment gateway.
        - Queues a service log via ``queue_service_log()`` when ``log_key`` is set.
          Payment ``source`` is stripped before queuing.

        Args:
            input_data (PaymentChargeInput): Validated charge request contract.
            backend_class (Any, optional): Gateway backend import path, class,
                or instance supplied by the caller.
            default_currency (str, optional): ISO currency used when input omits
                ``currency``. Defaults to ``"USD"``.
            log_key (str, optional): Registered destination log model key.

        Returns:
            PaymentChargeOutput: Standardized charge outcome dataclass.

        Raises:
            RuntimeError: ``input_data`` is not a ``PaymentChargeInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, PaymentChargeInput):
            raise RuntimeError("Invalid service contract")

        reference_id = input_data.reference_id or str(uuid.uuid4())
        input_data.reference_id = reference_id
        currency = self._resolve_currency(input_data.currency, default_currency)
        input_data.currency = currency

        backend = self._get_backend(backend_class)
        gateway_name = backend.__class__.__name__
        LOGGER.info(
            "Processing payment charge amount=%s %s gateway=%s",
            input_data.amount,
            currency,
            gateway_name,
        )

        try:
            details = (
                backend.charge(
                    amount=input_data.amount,
                    currency=currency,
                    source=input_data.source,
                    **input_data.extra,
                )
                or {}
            )
            success = bool(details.get("success", False))
            output = self.OUTPUT_CONTRACT(
                success=success,
                transaction_id=str(details.get("transaction_id", "")),
                amount=str(input_data.amount),
                currency=currency,
                gateway=gateway_name,
                status="succeded" if success else "failed",
                message="" if success else str(details.get("error", "Failed")),
                reference_id=reference_id,
                details=details,
            )
        except Exception as exc:
            LOGGER.exception("Payment charge failed: %s", exc)
            output = self.OUTPUT_CONTRACT(
                success=False,
                amount=str(input_data.amount),
                currency=currency,
                gateway=gateway_name,
                status="failed",
                message=str(exc),
                traceback=traceback.format_exc(),
                reference_id=reference_id,
                details={"success": False, "error": str(exc)},
            )
        finally:
            # FIXME: dataclasses.replace triggers PaymentChargeInput._clean_source(),
            # coercing "" back to "default" instead of logging an empty string.
            # The secret token is still stripped.
            queue_service_log(
                service=self.service_label,
                log_key=log_key,
                input_data=dataclasses.replace(input_data, source=""),
                output=output,
                idempotency_key=f"{reference_id}:charge",
            )

        return output


class MockPaymentChargeService(PaymentChargeService):
    """
    Route integration mock mode through the caller-selected payment backend.
    """


PaymentChargeService.MOCK_SERVICE_CLASS = MockPaymentChargeService
