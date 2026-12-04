"""
Payment processing services supporting gateway backends, mock simulation, and log adapters.
"""

import abc
import logging
import traceback
from decimal import Decimal
from typing import Any

from core.services.base import BaseService
from core.services.payments.adapters import (
    LoggingPaymentServiceLogAdapter,
    PaymentServiceLogAdapter,
)
from core.services.payments.backends.console import ConsolePaymentBackend
from core.services.payments.contracts import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)

LOGGER = logging.getLogger(__name__)


class BasePaymentService(BaseService, abc.ABC):
    """
    Orchestrate payment charges and refunds, gateway resolution, exception
    isolation, and audit log adapter notifications.
    """

    SERVICE_KEY = "payment"  # pragma: allowlist secret
    CHARGE_INPUT_CONTRACT = PaymentChargeInput
    CHARGE_OUTPUT_CONTRACT = PaymentChargeOutput
    REFUND_INPUT_CONTRACT = PaymentRefundInput
    REFUND_OUTPUT_CONTRACT = PaymentRefundOutput
    INPUT_CONTRACT = PaymentChargeInput
    OUTPUT_CONTRACT = PaymentChargeOutput
    LOG_ADAPTER = LoggingPaymentServiceLogAdapter

    def __init__(
        self,
        log_adapter: PaymentServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the payment service with an optional default log adapter.

        Args:
            log_adapter (PaymentServiceLogAdapter, optional): Default log adapter.
                Defaults to ``LOG_ADAPTER``.
            **kwargs (Any): Optional ``BaseService`` context arguments.
        """
        super().__init__(log_adapter=log_adapter, **kwargs)

    def _resolve_charge_input(
        self,
        input_data: PaymentChargeInput,
        *,
        default_currency: str = "USD",
    ) -> PaymentChargeInput:
        """Normalize currency defaults for a payment charge input contract."""
        return self.CHARGE_INPUT_CONTRACT(
            amount=input_data.amount,
            currency=input_data.currency or default_currency,
            source=input_data.source,
            extra=input_data.extra,
        )

    def _resolve_refund_input(
        self,
        input_data: PaymentRefundInput,
        *,
        default_currency: str = "USD",
    ) -> PaymentRefundInput:
        """Normalize currency defaults for a payment refund input contract."""
        return self.REFUND_INPUT_CONTRACT(
            transaction_id=input_data.transaction_id,
            amount=input_data.amount,
            currency=input_data.currency or default_currency,
            extra=input_data.extra,
        )

    def charge(
        self,
        input_data: PaymentChargeInput,
        *,
        backend_class: Any = None,
        default_currency: str = "USD",
        log_adapter: PaymentServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> PaymentChargeOutput:
        """
        Execute a payment charge and record the outcome via the active log adapter.

        Side effects:
        - Calls ``backend.charge(...)`` on the resolved payment gateway.
        - Invokes ``record_charge_success`` or ``record_charge_failure`` on ``log_adapter``.

        Args:
            input_data (PaymentChargeInput): Charge request contract.
            backend_class (Any, optional): Gateway backend class or instance override.
            default_currency (str, optional): Fallback ISO currency code. Defaults to ``"USD"``.
            log_adapter (PaymentServiceLogAdapter, optional): Per-call adapter override.
            **adapter_kwargs (Any): Extra metadata forwarded to the log adapter.

        Returns:
            PaymentChargeOutput: Standardized charge outcome dataclass.
        """
        resolved_input = self._resolve_charge_input(
            input_data, default_currency=default_currency
        )
        backend = self._get_backend(backend_class)
        gateway_name = backend.__class__.__name__
        LOGGER.info(
            "Processing payment charge amount=%s %s gateway=%s",
            resolved_input.amount,
            resolved_input.currency,
            gateway_name,
        )

        adapter = log_adapter or self.log_adapter
        try:
            details = (
                backend.charge(
                    amount=resolved_input.amount,
                    currency=resolved_input.currency or default_currency,
                    source=resolved_input.source,
                    **resolved_input.extra,
                )
                or {}
            )
            success = bool(details.get("success", False))
            output = self.CHARGE_OUTPUT_CONTRACT(
                success=success,
                transaction_id=str(details.get("transaction_id", "")),
                amount=str(resolved_input.amount),
                currency=resolved_input.currency or default_currency,
                gateway=gateway_name,
                message="" if success else str(details.get("error", "Failed")),
                details=details,
            )
            if success:
                adapter.record_charge_success(resolved_input, output, **adapter_kwargs)
            else:
                adapter.record_charge_failure(resolved_input, output, **adapter_kwargs)
            return output
        except Exception as exc:
            LOGGER.exception("Payment charge failed: %s", exc)
            output = self.CHARGE_OUTPUT_CONTRACT(
                success=False,
                amount=str(resolved_input.amount),
                currency=resolved_input.currency or default_currency,
                gateway=gateway_name,
                message=str(exc),
                traceback=traceback.format_exc(),
                details={"success": False, "error": str(exc)},
            )
            adapter.record_charge_failure(resolved_input, output, **adapter_kwargs)
            return output

    def refund(
        self,
        input_data: PaymentRefundInput,
        *,
        backend_class: Any = None,
        default_currency: str = "USD",
        log_adapter: PaymentServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> PaymentRefundOutput:
        """
        Execute a payment refund and record the outcome via the active log adapter.

        Side effects:
        - Calls ``backend.refund(...)`` on the resolved payment gateway.
        - Invokes ``record_refund_success`` or ``record_refund_failure`` on ``log_adapter``.

        Args:
            input_data (PaymentRefundInput): Refund request contract.
            backend_class (Any, optional): Gateway backend class or instance override.
            default_currency (str, optional): Fallback ISO currency code. Defaults to ``"USD"``.
            log_adapter (PaymentServiceLogAdapter, optional): Per-call adapter override.
            **adapter_kwargs (Any): Extra metadata forwarded to the log adapter.

        Returns:
            PaymentRefundOutput: Standardized refund outcome dataclass.
        """
        resolved_input = self._resolve_refund_input(
            input_data, default_currency=default_currency
        )
        backend = self._get_backend(backend_class)
        gateway_name = backend.__class__.__name__
        LOGGER.info(
            "Processing payment refund tx=%s amount=%s %s gateway=%s",
            resolved_input.transaction_id,
            resolved_input.amount,
            resolved_input.currency,
            gateway_name,
        )

        adapter = log_adapter or self.log_adapter
        try:
            details = (
                backend.refund(
                    transaction_id=resolved_input.transaction_id,
                    amount=resolved_input.amount,
                    **resolved_input.extra,
                )
                or {}
            )
            success = bool(details.get("success", False))
            output = self.REFUND_OUTPUT_CONTRACT(
                success=success,
                refund_id=str(details.get("refund_id", "")),
                transaction_id=resolved_input.transaction_id,
                amount=str(resolved_input.amount or Decimal("0.00")),
                currency=resolved_input.currency or default_currency,
                gateway=gateway_name,
                message="" if success else str(details.get("error", "Failed")),
                details=details,
            )
            if success:
                adapter.record_refund_success(resolved_input, output, **adapter_kwargs)
            else:
                adapter.record_refund_failure(resolved_input, output, **adapter_kwargs)
            return output
        except Exception as exc:
            LOGGER.exception("Payment refund failed: %s", exc)
            output = self.REFUND_OUTPUT_CONTRACT(
                success=False,
                transaction_id=resolved_input.transaction_id,
                amount=str(resolved_input.amount or Decimal("0.00")),
                currency=resolved_input.currency or default_currency,
                gateway=gateway_name,
                message=str(exc),
                traceback=traceback.format_exc(),
                details={"success": False, "error": str(exc)},
            )
            adapter.record_refund_failure(resolved_input, output, **adapter_kwargs)
            return output

    @abc.abstractmethod
    def _get_backend(self, backend_class: Any = None) -> Any:
        """
        Build the active payment gateway backend instance.
        """
        raise NotImplementedError


class MockPaymentService(BasePaymentService):
    """
    Simulate payment charges and refunds through ``ConsolePaymentBackend``.
    """

    MOCK_BACKEND_CLASS = ConsolePaymentBackend

    def _get_backend(self, backend_class: Any = None) -> Any:
        """
        Build the console mock payment backend regardless of live gateway settings.

        Args:
            backend_class (Any, optional): Ignored in mock mode.

        Returns:
            ConsolePaymentBackend: Console payment backend instance.
        """
        return self.build_backend(self.MOCK_BACKEND_CLASS)


class PaymentService(BasePaymentService):
    """
    Process live payment charges and refunds through a configured ``BasePaymentBackend``.
    """

    MOCK_SERVICE_CLASS = MockPaymentService

    def _get_backend(self, backend_class: Any = None) -> Any:
        """
        Build the live payment gateway backend using extracted integration credentials.

        Args:
            backend_class (Any, optional): Backend class or instance override.
                Defaults to ``ConsolePaymentBackend``.

        Returns:
            Any: Configured payment gateway backend instance.
        """
        return self.build_backend(backend_class or ConsolePaymentBackend)
