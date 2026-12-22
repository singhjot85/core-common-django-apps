"""
Payment refund service supporting caller-selected gateway backends and mock mode.
"""

import logging
import traceback
import uuid
from decimal import Decimal
from typing import Any

from core.services.logging import queue_service_log
from core.services.payments.contracts import PaymentRefundInput, PaymentRefundOutput
from core.services.payments.service.base import BasePaymentService

LOGGER = logging.getLogger(__name__)


class PaymentRefundService(BasePaymentService):
    """
    Execute payment refunds through a caller-selected backend.
    """

    service_label = "CorePaymentRefundService"
    INPUT_CONTRACT = PaymentRefundInput
    OUTPUT_CONTRACT = PaymentRefundOutput

    def refund(
        self,
        input_data: PaymentRefundInput,
        *,
        backend_class: Any = None,
        default_currency: str = "USD",
        log_key: str | None = None,
    ) -> PaymentRefundOutput:
        """
        Execute a payment refund and queue its result when configured.

        Side effects:
        - Calls ``backend.refund(...)`` on the selected payment gateway.
        - Queues a service log via ``queue_service_log()`` when ``log_key`` is set.

        Args:
            input_data (PaymentRefundInput): Validated refund request contract.
            backend_class (Any, optional): Gateway backend import path, class,
                or instance supplied by the caller.
            default_currency (str, optional): ISO currency used when input omits
                ``currency``. Defaults to ``"USD"``.
            log_key (str, optional): Registered destination log model key.

        Returns:
            PaymentRefundOutput: Standardized refund outcome dataclass.

        Raises:
            RuntimeError: ``input_data`` is not a ``PaymentRefundInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, PaymentRefundInput):
            raise RuntimeError("Invalid service contract")

        reference_id = input_data.reference_id or str(uuid.uuid4())
        input_data.reference_id = reference_id
        currency = self._resolve_currency(input_data.currency, default_currency)
        input_data.currency = currency

        backend = self._get_backend(backend_class)
        gateway_name = backend.__class__.__name__
        LOGGER.info(
            "Processing payment refund tx=%s amount=%s %s gateway=%s",
            input_data.transaction_id,
            input_data.amount,
            currency,
            gateway_name,
        )

        try:
            details = (
                backend.refund(
                    transaction_id=input_data.transaction_id,
                    amount=input_data.amount,
                    **input_data.extra,
                )
                or {}
            )
            success = bool(details.get("success", False))
            output = self.OUTPUT_CONTRACT(
                success=success,
                refund_id=str(details.get("refund_id", "")),
                transaction_id=input_data.transaction_id,
                amount=str(input_data.amount or Decimal("0.00")),
                currency=currency,
                gateway=gateway_name,
                status="succeded" if success else "failed",
                message="" if success else str(details.get("error", "Failed")),
                reference_id=reference_id,
                details=details,
            )
        except Exception as exc:
            LOGGER.exception("Payment refund failed: %s", exc)
            output = self.OUTPUT_CONTRACT(
                success=False,
                transaction_id=input_data.transaction_id,
                amount=str(input_data.amount or Decimal("0.00")),
                currency=currency,
                gateway=gateway_name,
                status="failed",
                message=str(exc),
                traceback=traceback.format_exc(),
                reference_id=reference_id,
                details={"success": False, "error": str(exc)},
            )
        finally:
            queue_service_log(
                service=self.service_label,
                log_key=log_key,
                input_data=input_data,
                output=output,
                idempotency_key=f"{reference_id}:refund",
            )

        return output


class MockPaymentRefundService(PaymentRefundService):
    """
    Route integration mock mode through the caller-selected payment backend.
    """


PaymentRefundService.MOCK_SERVICE_CLASS = MockPaymentRefundService
