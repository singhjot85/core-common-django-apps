"""SMS delivery services using caller-selected backends and generic logs."""

import traceback
import typing
import uuid

from core.services.base import BaseService
from core.services.logging import queue_service_log
from core.services.sms.contracts import SMSInput, SMSOutput

if typing.TYPE_CHECKING:
    from core.services.sms.backends.base import BaseSMSBackend


class BaseSMSService(BaseService):
    """Send an SMS contract and return a result with a stable tracking ID."""

    service_label = "CoreSMSService"
    INPUT_CONTRACT = SMSInput
    OUTPUT_CONTRACT = SMSOutput

    def get_backend_init_kwargs(
        self,
        backend_class: type["BaseSMSBackend"],
        **kwargs: typing.Any,
    ) -> dict[str, typing.Any]:
        """
        Supply freshly decrypted integration credentials to the SMS backend.

        Returns an empty dict when no integration is attached to the service.

        Args:
            backend_class (type[BaseSMSBackend]): Resolved SMS backend class.
            **kwargs (Any): Explicit kwargs passed to ``_build_backend()``.

        Returns:
            dict[str, Any]: Decrypted credential kwargs for backend construction.
        """
        return self.get_credentials()

    def send(
        self,
        input_data: SMSInput,
        *,
        backend_class: str,
        log_key: str | None = None,
        default_from_number: str | None = None,
    ) -> SMSOutput:
        """Send one message and queue its result when a log key is supplied.

        The caller selects the backend. One tracking ID is reused in the input,
        output, and log idempotency key. Delivery exceptions become failed
        results; logging configuration errors can still raise.

        Side effects:
        - Sends an SMS through the selected backend.
        - Queues the service log when ``log_key`` is supplied.

        Args:
            input_data (SMSInput): Recipient, rendered message, and metadata.
            backend_class (str): Dotted import path for the SMS backend.
            log_key (str, optional): Registered destination log model key.
            default_from_number (str, optional): Sender value passed to the
                backend's ``_from`` constructor argument.

        Returns:
            SMSOutput: Delivery status, message, traceback, and tracking ID.

        Raises:
            ImproperlyConfigured: The supplied log key is not registered.
        """
        tracking_id = input_data.tracking_id or str(uuid.uuid4())
        input_data.tracking_id = tracking_id
        response = self.OUTPUT_CONTRACT(
            success=False,
            tracking_id=tracking_id,
            status="failed",
            message="Failed",
        )

        try:
            backend: "BaseSMSBackend" = self._build_backend(
                backend_class, _from=default_from_number
            )
            success = backend.send_sms(
                to=input_data.to,
                message=input_data.message,
                **input_data.extra,
            )
            response = self.OUTPUT_CONTRACT(
                success=success,
                tracking_id=tracking_id,
                status="succeded" if success else "failed",
                message="Delivered" if success else "Failed",
            )
        except Exception as exc:
            response = self.OUTPUT_CONTRACT(
                success=False,
                tracking_id=tracking_id,
                status="failed",
                message=str(exc),
                traceback=traceback.format_exc(),
            )
        finally:
            queue_service_log(
                service=self.service_label,
                log_key=log_key,
                input_data=input_data,
                output=response,
                idempotency_key=tracking_id,
            )

        return response


class MockSMSService(BaseSMSService):
    """Route integration mock mode through the caller-selected backend."""


class SMSService(BaseSMSService):
    """Deliver SMS messages through the caller-selected backend."""

    MOCK_SERVICE_CLASS: type[BaseService] = MockSMSService
