"""
Concrete service log adapters for email integrations.
"""

import logging
from typing import Any

from core.apps.integrations.email.tasks import log_email_dispatch
from core.services.email import EmailInput, EmailOutput, EmailServiceLogAdapter
from core.utils.tasks import queue_task

LOGGER = logging.getLogger(__name__)


class IntegrationEmailServiceLogAdapter(EmailServiceLogAdapter):
    """
    Persist email delivery attempts to ``EmailLog`` via Celery ``log_email_dispatch``.
    """

    def _record(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Queue ``log_email_dispatch`` with delivery status, tracking ID, and context.

        Args:
            input_data (EmailInput): Resolved email payload.
            output_data (EmailOutput): Email dispatch output contract.
            **kwargs (Any): Optional ``template_id`` metadata.

        Returns:
            Any: Queued Celery task result handle.
        """
        return queue_task(
            log_email_dispatch,
            on_commit=False,
            task_kwargs={
                "recipient": input_data.to,
                "subject": input_data.subject,
                "status": output_data.status,
                "tracking_id": output_data.tracking_id,
                "template_id": kwargs.get("template_id"),
                "backend": output_data.backend,
                "message": output_data.message,
                "traceback": output_data.traceback,
                "context": input_data.context,
            },
        )
