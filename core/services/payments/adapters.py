"""
Log adapter templates for Payment processing service.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.payments.contracts import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)

LOGGER = logging.getLogger(__name__)


class PaymentServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for payment operation audit logging.

    Exposes ``record_charge_success``, ``record_charge_failure``,
    ``record_refund_success``, and ``record_refund_failure`` before delegating to ``_record``.
    """

    def record(
        self,
        operation: str,
        input_data: PaymentChargeInput | PaymentRefundInput,
        output_data: PaymentChargeOutput | PaymentRefundOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Route payment outcome to the corresponding operation success/failure hook.
        """
        if operation == "refund":
            if output_data.success:
                return self.record_refund_success(input_data, output_data, **kwargs)
            return self.record_refund_failure(input_data, output_data, **kwargs)
        if output_data.success:
            return self.record_charge_success(input_data, output_data, **kwargs)
        return self.record_charge_failure(input_data, output_data, **kwargs)

    def record_charge_success(
        self,
        input_data: PaymentChargeInput,
        output_data: PaymentChargeOutput,
        **kwargs: Any,
    ) -> Any:
        """Finalize successful charge metadata and delegate to ``_record``."""
        output_data.status = "succeded"
        output_data.message = output_data.message or "Charged"
        return self._record("charge", input_data, output_data, **kwargs)

    def record_charge_failure(
        self,
        input_data: PaymentChargeInput,
        output_data: PaymentChargeOutput,
        **kwargs: Any,
    ) -> Any:
        """Finalize failed charge metadata and delegate to ``_record``."""
        output_data.status = "failed"
        output_data.message = output_data.message or "Failed"
        return self._record("charge", input_data, output_data, **kwargs)

    def record_refund_success(
        self,
        input_data: PaymentRefundInput,
        output_data: PaymentRefundOutput,
        **kwargs: Any,
    ) -> Any:
        """Finalize successful refund metadata and delegate to ``_record``."""
        output_data.status = "succeded"
        output_data.message = output_data.message or "Refunded"
        return self._record("refund", input_data, output_data, **kwargs)

    def record_refund_failure(
        self,
        input_data: PaymentRefundInput,
        output_data: PaymentRefundOutput,
        **kwargs: Any,
    ) -> Any:
        """Finalize failed refund metadata and delegate to ``_record``."""
        output_data.status = "failed"
        output_data.message = output_data.message or "Failed"
        return self._record("refund", input_data, output_data, **kwargs)

    @abc.abstractmethod
    def _record(
        self,
        operation: str,
        input_data: PaymentChargeInput | PaymentRefundInput,
        output_data: PaymentChargeOutput | PaymentRefundOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Persist or emit an audit log for a payment operation.
        """
        raise NotImplementedError


class LoggingPaymentServiceLogAdapter(PaymentServiceLogAdapter):
    """
    Default payment log adapter emitting structured application logs.
    """

    def _record(
        self,
        operation: str,
        input_data: PaymentChargeInput | PaymentRefundInput,
        output_data: PaymentChargeOutput | PaymentRefundOutput,
        **kwargs: Any,
    ) -> None:
        if output_data.success:
            LOGGER.info(
                "[PaymentService] %s succeeded tx=%s amount=%s %s gateway=%s",
                operation,
                output_data.transaction_id,
                output_data.amount,
                output_data.currency,
                output_data.gateway,
            )
        else:
            LOGGER.error(
                "[PaymentService] %s failed tx=%s amount=%s %s gateway=%s error=%s",
                operation,
                output_data.transaction_id,
                output_data.amount,
                output_data.currency,
                output_data.gateway,
                output_data.message,
            )
