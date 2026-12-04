"""
Log adapter templates for Email delivery service.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.email.contracts import EmailInput, EmailOutput

LOGGER = logging.getLogger(__name__)


class EmailServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for email dispatch audit logging.

    Exposes ``record_email_success`` and ``record_email_failure`` event methods
    that normalize status/message fields before delegating to ``_record``.
    """

    def record(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Route email outcome to ``record_email_success`` or ``record_email_failure``.
        """
        if output_data.success:
            return self.record_email_success(input_data, output_data, **kwargs)
        return self.record_email_failure(input_data, output_data, **kwargs)

    def record_email_success(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Finalize success metadata and delegate to ``_record``.
        """
        output_data.status = "succeded"
        output_data.message = output_data.message or "Delivered"
        return self._record(input_data, output_data, **kwargs)

    def record_email_failure(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Finalize failure metadata and delegate to ``_record``.
        """
        output_data.status = "failed"
        output_data.message = output_data.message or "Failed"
        return self._record(input_data, output_data, **kwargs)

    @abc.abstractmethod
    def _record(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Persist or emit an audit log for an email dispatch attempt.
        """
        raise NotImplementedError


class LoggingEmailServiceLogAdapter(EmailServiceLogAdapter):
    """
    Default email log adapter emitting structured application logs.
    """

    def _record(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs: Any,
    ) -> None:
        if output_data.success:
            LOGGER.info(
                "[EmailService] Sent to=%s backend=%s tracking_id=%s",
                input_data.to,
                output_data.backend,
                output_data.tracking_id,
            )
        else:
            LOGGER.error(
                "[EmailService] Failed to=%s backend=%s tracking_id=%s error=%s",
                input_data.to,
                output_data.backend,
                output_data.tracking_id,
                output_data.message,
            )
