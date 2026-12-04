"""
Concrete service log adapters for payment integrations.
"""

from typing import Any

from core.apps.integrations.payments.tasks import log_payment_dispatch
from core.services.payments import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
    PaymentServiceLogAdapter,
)
from core.utils.tasks import queue_task


class IntegrationPaymentServiceLogAdapter(PaymentServiceLogAdapter):
    """
    Persist payment charge/refund attempts to ``PaymentLog`` via Celery ``log_payment_dispatch``.
    """

    def _record(
        self,
        operation: str,
        input_data: PaymentChargeInput | PaymentRefundInput,
        output_data: PaymentChargeOutput | PaymentRefundOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Queue ``log_payment_dispatch`` with gateway response, amounts, and status.
        """
        source = (
            input_data.source
            if isinstance(input_data, PaymentChargeInput)
            else f"refund_{input_data.transaction_id}"
        )
        return queue_task(
            log_payment_dispatch,
            on_commit=False,
            task_kwargs={
                "transaction_id": output_data.transaction_id,
                "amount": output_data.amount,
                "currency": output_data.currency,
                "status": output_data.status,
                "gateway": output_data.gateway,
                "source": source,
                "message": output_data.message,
                "traceback": output_data.traceback,
                "details": output_data.details,
            },
        )
