"""
SMS delivery services supporting live backends, mock simulation, and log adapters.
"""

import abc
import logging
import traceback
import uuid
from typing import Any, Callable

from core.services.base import BaseService
from core.services.sms.adapters import (
    LoggingSMSServiceLogAdapter,
    SMSServiceLogAdapter,
)
from core.services.sms.backends.console import ConsoleSMSBackend
from core.services.sms.contracts import SMSInput, SMSOutput

LOGGER = logging.getLogger(__name__)

SMSTemplateRenderer = Callable[[str, dict[str, Any]], str]


class BaseSMSService(BaseService, abc.ABC):
    """
    Abstract SMS delivery workflow handling input resolution, template rendering,
    ``Integration`` credential extraction, error isolation, and log adapters.
    """

    SERVICE_KEY = "sms"  # pragma: allowlist secret

    def __init__(
        self,
        log_adapter: SMSServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the SMS service with an optional default log adapter.

        Args:
            log_adapter (SMSServiceLogAdapter, optional): Default log adapter.
                Defaults to ``LoggingSMSServiceLogAdapter``.
            **kwargs (Any): Optional ``BaseService`` context arguments.
        """
        super().__init__(
            log_adapter=log_adapter or LoggingSMSServiceLogAdapter(),
            **kwargs,
        )

    def _resolve_input(
        self,
        input_data: SMSInput,
        *,
        template_renderer: SMSTemplateRenderer | None = None,
    ) -> SMSInput:
        """
        Render template when requested and populate tracking defaults.
        """
        message = input_data.message
        if input_data.template_key and template_renderer is not None:
            message = template_renderer(input_data.template_key, input_data.context)

        return SMSInput(
            to=input_data.to,
            message=message or "",
            template_key=input_data.template_key,
            context=input_data.context,
            tracking_id=input_data.tracking_id or str(uuid.uuid4()),
            extra=input_data.extra,
        )

    def send(
        self,
        input_data: SMSInput,
        *,
        backend_class: Any = None,
        template_renderer: SMSTemplateRenderer | None = None,
        log_adapter: SMSServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> SMSOutput:
        """
        Execute SMS dispatch and notify the configured log adapter.
        """
        resolved_input = self._resolve_input(
            input_data,
            template_renderer=template_renderer,
        )
        backend = self._get_backend(backend_class)
        backend_name = backend.__class__.__name__
        LOGGER.info(
            "Dispatching SMS to=%s backend=%s tracking_id=%s",
            resolved_input.to,
            backend_name,
            resolved_input.tracking_id,
        )

        adapter = log_adapter or self.log_adapter
        try:
            success = backend.send_sms(
                to=resolved_input.to,
                message=resolved_input.message,
                **resolved_input.extra,
            )
            output = SMSOutput(
                success=success,
                tracking_id=resolved_input.tracking_id or "",
                backend=backend_name,
            )
            if success:
                adapter.record_sms_success(resolved_input, output, **adapter_kwargs)
            else:
                adapter.record_sms_failure(resolved_input, output, **adapter_kwargs)
            return output
        except Exception as exc:
            LOGGER.exception("Failed to send SMS to %s: %s", resolved_input.to, exc)
            output = SMSOutput(
                success=False,
                tracking_id=resolved_input.tracking_id or "",
                backend=backend_name,
                message=str(exc),
                traceback=traceback.format_exc(),
            )
            adapter.record_sms_failure(resolved_input, output, **adapter_kwargs)
            return output

    @abc.abstractmethod
    def _get_backend(self, backend_class: Any = None) -> Any:
        """
        Build the active SMS transport backend instance.
        """
        raise NotImplementedError


class MockSMSService(BaseSMSService):
    """
    Simulated SMS delivery service always routing through ``ConsoleSMSBackend``.
    """

    MOCK_BACKEND_CLASS = ConsoleSMSBackend

    def _get_backend(self, backend_class: Any = None) -> Any:
        return self.build_backend(self.MOCK_BACKEND_CLASS)


class SMSService(BaseSMSService):
    """
    SMS delivery service delegating to a configured ``BaseSMSBackend``.
    """

    MOCK_SERVICE_CLASS = MockSMSService

    def _get_backend(self, backend_class: Any = None) -> Any:
        return self.build_backend(backend_class or ConsoleSMSBackend)
