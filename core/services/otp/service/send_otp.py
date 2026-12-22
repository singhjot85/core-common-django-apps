"""
OTP generation, caching, and optional delivery orchestration service.
"""

import dataclasses
import traceback
import typing
import uuid

from core.services.logging import queue_service_log
from core.services.otp.contracts import SendOTPInput, SendOTPOutput
from core.services.otp.service.base import BaseOTPService
from core.services.otp.signals import post_otp_send, pre_otp_send


class SendOTPService(BaseOTPService):
    """
    Generate and cache an OTP code, optionally invoking a delivery callable.

    Transport delivery (email, SMS, etc.) is injected by the caller via
    ``delivery_callable`` rather than imported directly, keeping this service
    decoupled from channel adapters and domain models.

    Stores the generated ``reference_id`` in server-side cache alongside the
    hashed OTP so subsequent verify and lockout events can link to the send
    event in append-only logs without client round-tripping.
    """

    service_label = "CoreSendOTPService"
    INPUT_CONTRACT = SendOTPInput
    OUTPUT_CONTRACT = SendOTPOutput

    def send(
        self,
        input_data: SendOTPInput,
        *,
        log_key: str | None = None,
        deliver: bool = False,
        delivery_callable: typing.Callable[..., typing.Any] | None = None,
        delivery_kwargs: dict[str, typing.Any] | None = None,
        **kwargs: typing.Any,
    ) -> SendOTPOutput:
        """
        Generate, cache, and optionally deliver one OTP code.

        Fires ``pre_otp_send`` before generation and ``post_otp_send`` after
        caching. When ``deliver`` is True, delegates dispatch to
        ``BaseOTPService.deliver()``. Exceptions during execution are captured
        into a failed ``SendOTPOutput`` and queued for logging.

        The plaintext OTP code is returned in ``SendOTPOutput.code`` for callers
        handling their own delivery, but is stripped before queuing the log task
        so secrets never enter Celery messages.

        Side effects:
        - Writes hashed OTP and ``reference_id`` to ``cache`` and resets its
          attempt counter.
        - Sends ``pre_otp_send`` and ``post_otp_send`` signals.
        - Invokes ``delivery_callable`` (and delivery signals) when ``deliver`` is True.
        - Queues an append-only service log via ``queue_service_log()`` when
          ``log_key`` is set.

        Args:
            input_data (SendOTPInput): Validated OTP generation parameters and
                recipient info.
            log_key (str, optional): Registered destination log model key.
            deliver (bool, optional): Invoke ``delivery_callable`` after caching
                the OTP. Defaults to False.
            delivery_callable (Callable, optional): Transport callable used when
                ``deliver`` is True.
            delivery_kwargs (dict[str, Any], optional): Base arguments passed to
                ``delivery_callable`` (such as ``template_key``).
            **kwargs (Any): Additional keyword arguments forwarded to signals and
                ``deliver()``.

        Returns:
            SendOTPOutput: Outcome containing ``success``, ``status``, ``code``,
                ``reference_id``, and error details on failure.

        Raises:
            RuntimeError: ``input_data`` is not a ``SendOTPInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, SendOTPInput):
            raise RuntimeError("Invalid service contract")

        reference_id = input_data.reference_id or str(uuid.uuid4())
        input_data.reference_id = reference_id
        response: SendOTPOutput | None = None

        try:
            pre_otp_send.send(sender=self, input_data=input_data, **kwargs)

            code = self.generate_code(length=input_data.length)
            self.set_otp_cache(
                input_data.identifier,
                code,
                timeout=input_data.expiry_seconds,
                namespace=input_data.namespace,
                reference_id=reference_id,
            )
            response = self.success_response(code, reference_id)
            post_otp_send.send(
                sender=self, input_data=input_data, output_data=response, **kwargs
            )

            if deliver:
                self.deliver(
                    delivery_data={
                        "code": code,
                        "identifier": input_data.identifier,
                        "reference_id": reference_id,
                    },
                    delivery_callable=delivery_callable,
                    delivery_kwargs=delivery_kwargs,
                    **kwargs,
                )
        except Exception as exc:
            response = self.failed_response(
                reference_id,
                message=str(exc),
                error_trace=traceback.format_exc(),
            )
        finally:
            if response is None:
                response = self.failed_response(
                    reference_id,
                    message="OTP send exited without a response.",
                    error_trace="",
                )
            queue_service_log(
                service=self.service_label,
                log_key=log_key,
                input_data=input_data,
                output=self._redact_output_for_log(response),
                idempotency_key=reference_id,
            )

        return response

    @staticmethod
    def _redact_output_for_log(output: SendOTPOutput) -> SendOTPOutput:
        """
        Return a copy of ``output`` with the plaintext OTP code removed.
        """
        return dataclasses.replace(output, code="")

    def success_response(self, code: str, reference_id: str) -> SendOTPOutput:
        """
        Build a successful ``SendOTPOutput`` for the generated OTP.

        Args:
            code (str): Generated plaintext OTP code.
            reference_id (str): Correlation ID assigned to this OTP lifecycle.

        Returns:
            SendOTPOutput: Output contract with ``success=True``.
        """
        return self.OUTPUT_CONTRACT(
            success=True,
            status="sent",
            code=code,
            reference_id=reference_id,
            message="OTP dispatched successfully.",
        )

    def failed_response(
        self, reference_id: str, message: str, error_trace: str
    ) -> SendOTPOutput:
        """
        Build a failed ``SendOTPOutput`` preserving the lifecycle reference ID.

        Args:
            reference_id (str): Correlation ID assigned to this OTP lifecycle.
            message (str): Human-readable failure reason.
            error_trace (str): Formatted traceback string.

        Returns:
            SendOTPOutput: Output contract with ``success=False``.
        """
        return self.OUTPUT_CONTRACT(
            success=False,
            reference_id=reference_id,
            status="failed",
            message=message,
            traceback=error_trace,
        )
