"""
Log adapter templates for OTP generation, dispatch, and verification.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.otp.contracts import (
    OTPSendInput,
    OTPSendOutput,
    OTPVerifyInput,
    OTPVerifyOutput,
)

LOGGER = logging.getLogger(__name__)


class OTPServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for OTP lifecycle audit logging.

    Exposes ``record_otp_sent``, ``record_otp_failed``, and ``record_otp_verified``
    before delegating persistence to ``_record``.
    """

    def record(
        self,
        event: str,
        input_data: OTPSendInput | OTPVerifyInput,
        output_data: OTPSendOutput | OTPVerifyOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Route OTP event to the corresponding lifecycle log hook.
        """
        if event == "otp_verified":
            return self.record_otp_verified(input_data, output_data, **kwargs)
        if getattr(output_data, "success", False):
            return self.record_otp_sent(input_data, output_data, **kwargs)
        return self.record_otp_failed(input_data, output_data, **kwargs)

    def record_otp_sent(
        self,
        input_data: OTPSendInput,
        output_data: OTPSendOutput,
        **kwargs: Any,
    ) -> Any:
        """Finalize sent metadata and delegate to ``_record``."""
        output_data.status = "sent"
        output_data.message = output_data.message or "OTP dispatched successfully."
        return self._record("otp_sent", input_data, output_data, **kwargs)

    def record_otp_failed(
        self,
        input_data: OTPSendInput,
        output_data: OTPSendOutput,
        **kwargs: Any,
    ) -> Any:
        """Finalize failed metadata and delegate to ``_record``."""
        output_data.status = "failed"
        output_data.message = output_data.message or "Failed to deliver OTP."
        return self._record("otp_failed", input_data, output_data, **kwargs)

    def record_otp_verified(
        self,
        input_data: OTPVerifyInput,
        output_data: OTPVerifyOutput,
        **kwargs: Any,
    ) -> Any:
        """Record successful OTP verification and delegate to ``_record``."""
        return self._record("otp_verified", input_data, output_data, **kwargs)

    @abc.abstractmethod
    def _record(
        self,
        event: str,
        input_data: OTPSendInput | OTPVerifyInput,
        output_data: OTPSendOutput | OTPVerifyOutput,
        **kwargs: Any,
    ) -> Any:
        """
        Persist or emit an audit log for an OTP event.
        """
        raise NotImplementedError


class LoggingOTPServiceLogAdapter(OTPServiceLogAdapter):
    """
    Default OTP log adapter emitting structured application logs.
    """

    def _record(
        self,
        event: str,
        input_data: OTPSendInput | OTPVerifyInput,
        output_data: OTPSendOutput | OTPVerifyOutput,
        **kwargs: Any,
    ) -> None:
        if event == "otp_failed":
            LOGGER.warning(
                "[OTPService] %s recipient=%s error=%s",
                event,
                input_data.identifier,
                output_data.message,
            )
        else:
            LOGGER.info(
                "[OTPService] %s recipient=%s",
                event,
                input_data.identifier,
            )
