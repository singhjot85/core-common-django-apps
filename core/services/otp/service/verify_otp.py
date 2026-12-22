"""
OTP verification service with automatic lockout delegation on repeated failures.
"""

import dataclasses
import hmac
import typing
import uuid
from typing import Any

from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

from core.services.logging import queue_service_log
from core.services.otp.contracts import (
    LockoutAttemptInput,
    OTPVerifyInput,
    OTPVerifyOutput,
)
from core.services.otp.service.base import BaseOTPService
from core.services.otp.service.lockout_otp import LockoutOTPService
from core.services.otp.signals import post_otp_verify, pre_otp_verify


class VerifyOTPService(BaseOTPService):
    """
    Verify a submitted OTP code against cached HMAC digest and trigger lockout
    automatically when failed attempts reach ``max_attempts``.

    Callers should only check ``if not LockoutOTPService.is_locked(...):`` and
    then invoke ``verify(...)``. Failed verification attempts delegate directly
    to ``LockoutOTPService.record_failed_attempt()``, which handles attempt
    counting, cache lockout, caller ``on_lock`` callbacks, and notification
    delivery via ``BaseOTPService.deliver()``.

    Links append-only log events back to the originating send event using the
    server-side cached ``reference_id`` stored by ``SendOTPService``.
    """

    service_label = "CoreVerifyOTPService"
    INPUT_CONTRACT = OTPVerifyInput
    OUTPUT_CONTRACT = OTPVerifyOutput

    def _resolve_reference_id(self, input_data: OTPVerifyInput) -> str:
        """
        Return explicit ``reference_id``, cached send ``reference_id``, or a new UUID.
        """
        if input_data.reference_id:
            return input_data.reference_id
        cached_ref = self.get_reference_id(
            input_data.identifier, namespace=input_data.namespace
        )
        return cached_ref or str(uuid.uuid4())

    @staticmethod
    def _redact_input_for_log(input_data: OTPVerifyInput) -> OTPVerifyInput:
        """
        Return a copy of ``input_data`` with the submitted OTP code removed.
        """
        return dataclasses.replace(input_data, code="")

    def verify(
        self,
        input_data: OTPVerifyInput,
        *,
        log_key: str | None = None,
        lockout_log_key: str | None = None,
        on_lock: typing.Callable[..., dict[str, Any] | None] | None = None,
        deliver: bool = False,
        delivery_callable: typing.Callable[..., Any] | None = None,
        delivery_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> OTPVerifyOutput:
        """
        Verify a submitted OTP code and automatically lock out on repeated failures.

        Fires ``pre_otp_verify`` before checking cache and ``post_otp_verify``
        after producing the outcome. On mismatch, delegates attempt tracking and
        lockout notification to ``LockoutOTPService.record_failed_attempt()``
        when ``input_data.lockout_namespace`` is set.

        The submitted plaintext ``code`` is stripped before queuing logs so
        secrets never enter Celery messages.

        Side effects:
        - Deletes OTP hash, attempts, and cached ``reference_id`` on match.
        - Clears lockout attempt counter on match when ``lockout_namespace`` is set.
        - Delegates failed-attempt increment, lockout flag, ``on_lock``, and
          optional ``deliver()`` notification to ``LockoutOTPService`` on mismatch.
        - Sends ``pre_otp_verify`` and ``post_otp_verify`` signals.
        - Queues a redacted append-only service log when ``log_key`` is supplied.

        Args:
            input_data (OTPVerifyInput): Validated OTP verification contract.
            log_key (str, optional): Registered destination log model key for
                the verification event.
            lockout_log_key (str, optional): Registered log model key forwarded
                to ``LockoutOTPService`` on failed attempts.
            on_lock (Callable, optional): Caller callback invoked when lockout
                triggers. Receives ``identifier``, ``unlock_token``,
                ``reference_id``, and ``**kwargs``.
            deliver (bool, optional): Notify the target through
                ``BaseOTPService.deliver()`` when lockout triggers. Defaults to False.
            delivery_callable (Callable, optional): Transport callable forwarded
                to ``LockoutOTPService`` when ``deliver`` is True.
            delivery_kwargs (dict[str, Any], optional): Base delivery arguments
                such as ``template_key`` forwarded when ``deliver`` is True.
            **kwargs (Any): Extra keyword arguments forwarded to signals,
                ``on_lock``, and ``deliver()``.

        Returns:
            OTPVerifyOutput: Outcome containing ``valid``, ``identifier``,
                ``reference_id``, ``status``, ``message``, ``remaining_attempts``,
                and ``is_locked``.

        Raises:
            RuntimeError: ``input_data`` is not an ``OTPVerifyInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, OTPVerifyInput):
            raise RuntimeError("Invalid service contract")

        reference_id = self._resolve_reference_id(input_data)
        input_data.reference_id = reference_id

        pre_otp_verify.send(sender=self, input_data=input_data, **kwargs)

        stored_hash = cache.get(
            self.cache_key(input_data.identifier, namespace=input_data.namespace)
        )
        if not stored_hash:
            output = self.OUTPUT_CONTRACT(
                valid=False,
                identifier=input_data.identifier,
                reference_id=reference_id,
                status="expired",
                message=str(_("OTP has expired.")),
            )
            return self._finalize(input_data, output, log_key, **kwargs)

        expected_hash = self.hash_code(input_data.code)
        if hmac.compare_digest(stored_hash, expected_hash):
            self.clear_otp_cache(
                input_data.identifier,
                namespace=input_data.namespace,
                clear_ref=True,
            )
            if input_data.lockout_namespace:
                LockoutOTPService.clear_attempts(
                    input_data.identifier,
                    namespace=input_data.lockout_namespace,
                )
            output = self.OUTPUT_CONTRACT(
                valid=True,
                identifier=input_data.identifier,
                reference_id=reference_id,
                status="verified",
                message=str(_("OTP verified successfully.")),
            )
            return self._finalize(input_data, output, log_key, **kwargs)

        remaining_attempts: int | None = None
        is_locked = False
        message = str(_("Invalid OTP code."))

        if input_data.lockout_namespace:
            lockout_output = LockoutOTPService().record_failed_attempt(
                LockoutAttemptInput(
                    identifier=input_data.identifier,
                    namespace=input_data.lockout_namespace,
                    max_attempts=input_data.max_attempts,
                    attempt_timeout=input_data.expiry_seconds,
                    lockout_timeout=input_data.lockout_timeout,
                    otp_namespace=input_data.namespace,
                    reference_id=reference_id,
                ),
                log_key=lockout_log_key,
                on_lock=on_lock,
                deliver=deliver,
                delivery_callable=delivery_callable,
                delivery_kwargs=delivery_kwargs,
                **kwargs,
            )
            remaining_attempts = lockout_output.remaining_attempts
            is_locked = lockout_output.is_locked
            if is_locked:
                message = str(_("Too many failed attempts. Please request a new OTP."))

        output = self.OUTPUT_CONTRACT(
            valid=False,
            identifier=input_data.identifier,
            reference_id=reference_id,
            status="failed",
            message=message,
            remaining_attempts=remaining_attempts,
            is_locked=is_locked,
        )
        return self._finalize(input_data, output, log_key, **kwargs)

    def _finalize(
        self,
        input_data: OTPVerifyInput,
        output: OTPVerifyOutput,
        log_key: str | None,
        **kwargs: Any,
    ) -> OTPVerifyOutput:
        """
        Emit ``post_otp_verify`` and queue a redacted append-only log entry.
        """
        post_otp_verify.send(
            sender=self, input_data=input_data, output_data=output, **kwargs
        )
        event_key = f"{output.reference_id}:verify:{output.status}:{uuid.uuid4().hex}"
        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=self._redact_input_for_log(input_data),
            output=output,
            idempotency_key=event_key,
        )
        return output
