"""
Email delivery services supporting live backends and mock simulation.
"""

import abc
import logging
import traceback
import typing
import uuid

from django.core.mail import EmailMultiAlternatives

from core.services.base import BaseService
from core.services.email.contracts import EmailInput, EmailOutput
from core.services.logging import queue_service_log

if typing.TYPE_CHECKING:
    from django.core.mail.backends.base import BaseEmailBackend

LOGGER = logging.getLogger(__name__)


class BaseEmailService(BaseService, abc.ABC):
    """
    Orchestrate email input resolution, template rendering, backend construction,
    exception isolation, and optional domain log dispatch.
    """

    service_label = "CoreEmailService"
    INPUT_CONTRACT: EmailInput = EmailInput
    OUTPUT_CONTRACT: EmailOutput = EmailOutput

    def send(
        self,
        input_data: EmailInput,
        *,
        backend_class: str = None,
        log_key: str | None = None,
        default_from_email: str | None = None,
    ) -> EmailOutput:
        """
        Send one email and queue its result for domain logging when configured.

        Creates one tracking ID per attempt and uses it for the message header,
        returned result, and log idempotency key. Delivery exceptions are
        returned as failed ``EmailOutput`` values rather than raised.

        Side effects:
        - Sends email through the selected Django backend.
        - Queues the service log task when ``log_key`` is supplied. Queue
          publication failures are logged and suppressed; invalid log
          configuration can raise.

        Args:
            input_data (EmailInput): Structured email delivery payload.
            backend_class (str, optional): Django email backend import path.
                Defaults to Django's configured backend when omitted.
            log_key (str, optional): Registered destination log model key.
            default_from_email (str, optional): Sender used when the input has
                no ``from_email`` value.

        Returns:
            EmailOutput: Standardized delivery outcome dataclass.

        Raises:
            ImproperlyConfigured: The supplied log key is not registered.
        """
        if not input_data.from_email and default_from_email:
            input_data.from_email = default_from_email

        response = None
        tracking_id = input_data.tracking_id or str(uuid.uuid4())
        input_data.tracking_id = tracking_id
        try:
            message = self.message_from_contract(
                input_data, tracking_id, connection=backend_class
            )
            response = self.send_message(message, tracking_id)
        except Exception as excp:
            response = self.failure_contract(
                message=str(excp),
                tracking_id=tracking_id,
                error_trace=traceback.format_exc(),
            )
        finally:
            response.tracking_id = tracking_id
            queue_service_log(
                service=self.service_label,
                log_key=log_key,
                input_data=input_data,
                output=response,
                idempotency_key=tracking_id,
            )

        return response

    def post_backend_init(
        self,
        backend_instance: "BaseEmailBackend",
        **kwargs: typing.Any,
    ) -> None:
        """
        Open the email backend connection immediately after instantiation.

        Respects Django's ``fail_silently`` contract: when ``open()`` returns
        ``False``, logs an error instead of raising.

        Side effects:
        - Calls ``backend_instance.open()``.
        - Logs an error if ``open()`` explicitly returns ``False``.

        Args:
            backend_instance (BaseEmailBackend): Newly constructed email backend.
            **kwargs (Any): Explicit kwargs passed to ``_build_backend()``.
        """
        opened = backend_instance.open()
        if opened is False:
            # Respect Django's fail_silently contract when open() signals failure.
            LOGGER.error(f"[{backend_instance}] Error opening email connection...")

    def get_backend_init_kwargs(
        self,
        backend_class: type["BaseEmailBackend"],
        **kwargs: typing.Any,
    ) -> dict[str, typing.Any]:
        """
        Supply freshly decrypted integration credentials to the email backend.

        Returns an empty dict when no integration is attached to the service.

        Args:
            backend_class (type[BaseEmailBackend]): Resolved email backend class.
            **kwargs (Any): Explicit kwargs passed to ``_build_backend()``.

        Returns:
            dict[str, Any]: Decrypted credential kwargs for backend construction.
        """
        return self.get_credentials()

    def message_from_contract(
        self, input_data: EmailInput, tracking_id: str, connection: str = None
    ):
        """
        Build a Django email message with the attempt's tracking ID as its header.

        Args:
            input_data (EmailInput): Recipient, sender, subject, body, and headers.
            tracking_id (str): ID assigned to this send attempt.
            connection (str, optional): Django backend import path.

        Returns:
            EmailMultiAlternatives: Ready to send email message.
        """
        if connection:
            connection: "BaseEmailBackend" = self._build_backend(
                backend_class=connection, fail_silently=False
            )

        message = EmailMultiAlternatives(
            subject=input_data.subject,
            body=input_data.plain_body,
            from_email=input_data.from_email,
            to=[input_data.to],
            connection=connection,
            headers={"message-id": tracking_id},
            **input_data.extra,
        )

        if input_data.html_body:
            message.attach_alternative(input_data.html_body, "text/html")

        for attachment in input_data.attachments:
            message.attach(attachment.filename, attachment.content, attachment.mimetype)

        return message

    def failure_contract(
        self, tracking_id: str, message: str, error_trace, *args, **kwargs
    ):
        """
        Create a failed delivery result while preserving the attempt's tracking ID.

        Args:
            tracking_id (str): ID assigned to the failed send attempt.
            message (str): Error message from message construction or delivery.
            error_trace (str): Formatted traceback for the failure.

        Returns:
            EmailOutput: Failed result with error text and traceback.
        """
        return self.OUTPUT_CONTRACT(
            success=False,
            tracking_id=tracking_id,
            message=message,
            traceback=error_trace,
        )

    def success_contract(self, tracking_id: str, *args, **kwargs):
        """
        Create a successful result with the current send attempt's tracking ID.

        Args:
            tracking_id (str): ID assigned to the send attempt.

        Returns:
            EmailOutput: Successful result with the supplied tracking ID.
        """
        return self.OUTPUT_CONTRACT(
            success=True,
            tracking_id=tracking_id,
            status="succeded",
        )

    def send_message(
        self, email_message: EmailMultiAlternatives, tracking_id: str
    ) -> EmailOutput:
        """
        Send a prepared email and return a result for the same tracking ID.

        The backend's return count is logged but does not affect the result;
        backend exceptions propagate to ``send``, which returns a failed result.

        Args:
            email_message (EmailMultiAlternatives): Prepared message and backend.
            tracking_id (str): ID assigned to this send attempt.

        Returns:
            EmailOutput: Successful result when Django's send call returns
                normally, even if its return count is zero.
        """
        # NOTE: most backend's would return a count, but this response
        # cannot be trusted for its structure, so only log it.
        count = email_message.send()
        LOGGER.info(f"Email sent sucessfully, backend response: {count}")
        return self.success_contract(tracking_id, count)


class MockEmailService(BaseEmailService):
    """
    Represent email delivery selected for a tenant integration in mock mode.
    """


class EmailService(BaseEmailService):
    """
    Deliver email through the configured Django email backend.
    """

    MOCK_SERVICE_CLASS: BaseEmailService = MockEmailService
