"""
Log adapter templates for SMS delivery service.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.sms.contracts import SMSInput, SMSOutput

LOGGER = logging.getLogger(__name__)


class SMSServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for SMS dispatch audit logging.

    Exposes ``record_sms_success`` and ``record_sms_failure`` event methods
    that normalize status/message fields before delegating to ``_record``.
    """

    def record(
        self,
        input_data: SMSInput,
        output_data: SMSOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Route SMS outcome to ``record_sms_success`` or ``record_sms_failure``.
        """
        if output_data.success:
            return self.record_sms_success(input_data, output_data, **kwargs)
        return self.record_sms_failure(input_data, output_data, **kwargs)

    def record_sms_success(
        self,
        input_data: SMSInput,
        output_data: SMSOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Finalize success metadata and delegate to ``_record``.
        """
        output_data.status = "succeded"
        output_data.message = output_data.message or "Delivered"
        return self._record(input_data, output_data, **kwargs)

    def record_sms_failure(
        self,
        input_data: SMSInput,
        output_data: SMSOutput,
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
        input_data: SMSInput,
        output_data: SMSOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Persist or emit an audit log for an SMS dispatch attempt.
        """
        raise NotImplementedError


class LoggingSMSServiceLogAdapter(SMSServiceLogAdapter):
    """
    Default SMS log adapter emitting structured application logs.
    """

    def _record(
        self,
        input_data: SMSInput,
        output_data: SMSOutput,
        **kwargs: Any,
    ) -> None:
        if output_data.success:
            LOGGER.info(
                "[SMSService] Sent to=%s backend=%s tracking_id=%s",
                input_data.to,
                output_data.backend,
                output_data.tracking_id,
            )
        else:
            LOGGER.error(
                "[SMSService] Failed to=%s backend=%s tracking_id=%s error=%s",
                input_data.to,
                output_data.backend,
                output_data.tracking_id,
                output_data.message,
            )
