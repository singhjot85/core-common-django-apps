"""
Email delivery services supporting live backends, mock simulation, and log adapters.
"""

import abc
import logging
import traceback
import uuid
from typing import Any, Callable

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection

from core.services.base import BaseService
from core.services.email.adapters import (
    EmailServiceLogAdapter,
    LoggingEmailServiceLogAdapter,
)
from core.services.email.backends.console import CoreConsoleEmailBackend
from core.services.email.contracts import EmailInput, EmailOutput

LOGGER = logging.getLogger(__name__)

TemplateRenderer = Callable[[str, dict[str, Any]], tuple[str, str, str | None]]


class BaseEmailService(BaseService, abc.ABC):
    """
    Orchestrate email input resolution, template rendering, backend construction,
    exception isolation, and audit log adapter notifications.
    """

    SERVICE_KEY = "email"  # pragma: allowlist secret
    INPUT_CONTRACT = EmailInput
    OUTPUT_CONTRACT = EmailOutput
    LOG_ADAPTER = LoggingEmailServiceLogAdapter

    def __init__(
        self,
        log_adapter: EmailServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the email service with an optional default log adapter.

        Args:
            log_adapter (EmailServiceLogAdapter, optional): Default log adapter.
                Defaults to ``LOG_ADAPTER``.
            **kwargs (Any): Optional ``BaseService`` context arguments.
        """
        super().__init__(log_adapter=log_adapter, **kwargs)

    def _resolve_input(
        self,
        input_data: EmailInput,
        *,
        default_from_email: str | None = None,
        template_renderer: TemplateRenderer | None = None,
    ) -> EmailInput:
        """
        Render templates when requested and populate sender and tracking defaults.
        """
        subject = input_data.subject
        plain_body = input_data.plain_body
        html_body = input_data.html_body

        if input_data.template_key and template_renderer is not None:
            subject, plain_body, html_body = template_renderer(
                input_data.template_key, input_data.context
            )

        resolved_from_email = (
            input_data.from_email
            or self.credentials.get("from_email")
            or default_from_email
        )
        return self.INPUT_CONTRACT(
            to=input_data.to,
            subject=subject or "",
            plain_body=plain_body or "",
            html_body=html_body,
            from_email=resolved_from_email,
            template_key=input_data.template_key,
            context=input_data.context,
            tracking_id=input_data.tracking_id or str(uuid.uuid4()),
            extra=input_data.extra,
        )

    def send(
        self,
        input_data: EmailInput,
        *,
        backend_class: Any = None,
        default_from_email: str | None = None,
        template_renderer: TemplateRenderer | None = None,
        log_adapter: EmailServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> EmailOutput:
        """
        Execute email dispatch and record the outcome via the active log adapter.

        Side effects:
        - Sends email via the resolved transport connection (or console mock backend).
        - Invokes ``record_email_success`` or ``record_email_failure`` on ``log_adapter``.

        Args:
            input_data (EmailInput): Structured email delivery payload.
            backend_class (Any, optional): Django email backend class or instance override.
            default_from_email (str, optional): Fallback sender address.
            template_renderer (TemplateRenderer, optional): Callable resolving
                ``(template_key, context)`` into ``(subject, plain_body, html_body)``.
            log_adapter (EmailServiceLogAdapter, optional): Per-call adapter override.
            **adapter_kwargs (Any): Extra metadata forwarded to the log adapter.

        Returns:
            EmailOutput: Standardized delivery outcome dataclass.
        """
        resolved_input = self._resolve_input(
            input_data,
            default_from_email=default_from_email,
            template_renderer=template_renderer,
        )
        connection = self._get_connection(backend_class)
        backend_name = connection.__class__.__name__
        LOGGER.info(
            "Dispatching email to=%s backend=%s tracking_id=%s",
            resolved_input.to,
            backend_name,
            resolved_input.tracking_id,
        )

        adapter = log_adapter or self.log_adapter
        try:
            success = self._send(
                resolved_input,
                connection=connection,
                default_from_email=default_from_email,
            )
            output = self.OUTPUT_CONTRACT(
                success=success,
                tracking_id=resolved_input.tracking_id or "",
                backend=backend_name,
            )
            if success:
                adapter.record_email_success(resolved_input, output, **adapter_kwargs)
            else:
                adapter.record_email_failure(resolved_input, output, **adapter_kwargs)
            return output
        except Exception as exc:
            LOGGER.exception("Failed to send email to %s: %s", resolved_input.to, exc)
            output = self.OUTPUT_CONTRACT(
                success=False,
                tracking_id=resolved_input.tracking_id or "",
                backend=backend_name,
                message=str(exc),
                traceback=traceback.format_exc(),
            )
            adapter.record_email_failure(resolved_input, output, **adapter_kwargs)
            return output

    def _build_email_message(
        self,
        input_data: EmailInput,
        *,
        connection: Any,
        default_from_email: str | None = None,
    ) -> EmailMultiAlternatives:
        """
        Construct an ``EmailMultiAlternatives`` instance from an ``EmailInput`` contract.
        """
        from_email = (
            input_data.from_email
            or default_from_email
            or getattr(settings, "DEFAULT_FROM_EMAIL", "")
        )
        email = EmailMultiAlternatives(
            subject=input_data.subject,
            body=input_data.plain_body,
            from_email=from_email,
            to=[input_data.to],
            connection=connection,
            headers={"message-id": input_data.tracking_id},
            **input_data.extra,
        )
        if input_data.html_body:
            email.attach_alternative(input_data.html_body, "text/html")
        return email

    @abc.abstractmethod
    def _get_connection(self, backend_class: Any = None) -> Any:
        """
        Build the active email transport connection instance.
        """
        raise NotImplementedError

    def _send(
        self,
        input_data: EmailInput,
        *,
        connection: Any,
        default_from_email: str | None = None,
    ) -> bool:
        """
        Build ``EmailMultiAlternatives`` and send through the resolved connection.
        """
        email = self._build_email_message(
            input_data,
            connection=connection,
            default_from_email=default_from_email,
        )
        sent_count = email.send(fail_silently=False)
        return sent_count > 0


class MockEmailService(BaseEmailService):
    """
    Simulate email delivery by routing all messages through ``CoreConsoleEmailBackend``.
    """

    MOCK_BACKEND_CLASS = CoreConsoleEmailBackend

    def _get_connection(self, backend_class: Any = None) -> Any:
        """
        Build the console mock email backend regardless of live backend settings.

        Args:
            backend_class (Any, optional): Ignored in mock mode.

        Returns:
            CoreConsoleEmailBackend: Console email backend instance.
        """
        return self.build_backend(self.MOCK_BACKEND_CLASS)


class EmailService(BaseEmailService):
    """
    Deliver live emails through a configured Django email backend connection.
    """

    MOCK_SERVICE_CLASS = MockEmailService

    def _get_connection(self, backend_class: Any = None) -> Any:
        """
        Build the live Django email backend using extracted integration credentials.

        Args:
            backend_class (Any, optional): Backend class or instance override.
                Falls back to Django's default ``get_connection()``.

        Returns:
            Any: Configured Django email backend connection.
        """
        if backend_class is not None:
            return self.build_backend(backend_class)
        return get_connection()
