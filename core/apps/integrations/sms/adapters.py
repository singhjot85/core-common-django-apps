"""
Concrete service log adapters for SMS integrations.
"""

import logging
from typing import Any

from core.apps.integrations.sms.tasks import log_sms_dispatch
from core.services.sms import SMSInput, SMSOutput, SMSServiceLogAdapter
from core.utils.tasks import queue_task

LOGGER = logging.getLogger(__name__)


class IntegrationSMSServiceLogAdapter(SMSServiceLogAdapter):
    """
    Persist SMS delivery attempts to ``SMSLog`` via Celery ``log_sms_dispatch``.
    """

    def _record(
        self,
        input_data: SMSInput,
        output_data: SMSOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Queue ``log_sms_dispatch`` with delivery status, tracking ID, and context.

        Args:
            input_data (SMSInput): Resolved SMS payload.
            output_data (SMSOutput): SMS dispatch output contract.
            **kwargs (Any): Optional ``template_id`` metadata.

        Returns:
            Any: Queued Celery task result handle.
        """
        return queue_task(
            log_sms_dispatch,
            on_commit=False,
            task_kwargs={
                "recipient": input_data.to,
                "status": output_data.status,
                "template_id": kwargs.get("template_id"),
                "tracking_id": output_data.tracking_id,
                "backend": output_data.backend,
                "message": output_data.message,
                "traceback": output_data.traceback,
                "context": input_data.context,
            },
        )
