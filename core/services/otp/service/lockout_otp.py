"""
OTP and authentication attempt lockout retention service.
"""

import dataclasses
import logging
import secrets
import typing
import uuid
from typing import Any

from django.core.cache import cache
from django.utils.translation import gettext_lazy as _

from core.services.logging import queue_service_log
from core.services.otp.contracts import (
    LockoutAttemptInput,
    LockoutAttemptOutput,
    UnlockInput,
    UnlockOutput,
    normalize_identifier,
)
from core.services.otp.service.base import BaseOTPService
from core.services.otp.signals import (
    post_otp_lockout,
    post_otp_unlock,
    pre_otp_lockout,
    pre_otp_unlock,
)

LOGGER = logging.getLogger(__name__)

DEFAULT_UNLOCK_FAILURE_MSG = _("The unlock link is invalid or has expired.")


class LockoutOTPService(BaseOTPService):
    """
    Track failed OTP/authentication attempts, enforce cache lockouts, and verify
    one-time unlock tokens.

    This service never queries or mutates caller models directly. Domain-level
    lock/unlock updates (for example setting ``user.is_active = False`` or
    clearing alternate identifiers) belong to the caller, wired through the
    optional ``on_lock`` / ``on_unlock`` callables or the ``pre_otp_lockout`` /
    ``post_otp_lockout`` / ``pre_otp_unlock`` / ``post_otp_unlock`` signals.

    Links append-only log events back to the originating OTP send event by
    reading the server-side cached ``reference_id`` stored by ``SendOTPService``.
    """

    service_label = "CoreOTPLockoutService"
    ATTEMPT_INPUT_CONTRACT = LockoutAttemptInput
    ATTEMPT_OUTPUT_CONTRACT = LockoutAttemptOutput
    UNLOCK_INPUT_CONTRACT = UnlockInput
    UNLOCK_OUTPUT_CONTRACT = UnlockOutput
    INPUT_CONTRACT = LockoutAttemptInput
    OUTPUT_CONTRACT = LockoutAttemptOutput

    @classmethod
    def is_locked(cls, identifier: Any, *, namespace: str = "auth") -> bool:
        """
        Return True if ``identifier`` currently has an active lockout entry in cache.

        Args:
            identifier (Any): Recipient email, username, or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"auth"``.

        Returns:
            bool: True when locked out, False otherwise.
        """
        clean = normalize_identifier(identifier)
        return bool(
            cache.get(cls.cache_key(clean, namespace=namespace, suffix="locked"))
        )

    @classmethod
    def clear_attempts(cls, identifier: Any, *, namespace: str = "auth") -> None:
        """
        Clear cached failed attempt counter and lockout flag for ``identifier``.

        Side effects:
        - Deletes attempt counter and lockout keys from ``cache``.

        Args:
            identifier (Any): Recipient email, username, or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"auth"``.
        """
        clean = normalize_identifier(identifier)
        cache.delete(cls.cache_key(clean, namespace=namespace, suffix="attempts"))
        cache.delete(cls.cache_key(clean, namespace=namespace, suffix="locked"))

    def _resolve_reference_id(self, input_data: LockoutAttemptInput) -> str:
        """
        Return the explicit ``reference_id``, cached send ``reference_id``, or a new UUID.
        """
        if input_data.reference_id:
            return input_data.reference_id
        if input_data.otp_namespace:
            cached_ref = self.get_reference_id(
                input_data.identifier, namespace=input_data.otp_namespace
            )
            if cached_ref:
                return cached_ref
        return str(uuid.uuid4())

    def record_failed_attempt(
        self,
        input_data: LockoutAttemptInput,
        *,
        log_key: str | None = None,
        on_lock: typing.Callable[..., dict[str, Any] | None] | None = None,
        deliver: bool = False,
        delivery_callable: typing.Callable[..., Any] | None = None,
        delivery_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> LockoutAttemptOutput:
        """
        Increment the failed attempt counter and trigger lockout when exhausted.

        Side effects:
        - Updates attempt counter in ``cache``, or deletes it, sets the lockout
          flag, and delegates to ``lock_target()`` once ``max_attempts`` is reached.
        - Queues a redacted append-only service log when ``log_key`` is supplied.

        Args:
            input_data (LockoutAttemptInput): Validated lockout policy contract.
            log_key (str, optional): Registered destination log model key.
            on_lock (Callable, optional): Forwarded to ``lock_target()`` when
                lockout triggers.
            deliver (bool, optional): Forwarded to ``lock_target()`` when lockout
                triggers. Defaults to False.
            delivery_callable (Callable, optional): Transport callable invoked via
                ``BaseOTPService.deliver()`` when ``deliver`` is True.
            delivery_kwargs (dict[str, Any], optional): Base delivery arguments
                such as ``template_key``.
            **kwargs (Any): Extra keyword arguments forwarded to signals,
                ``on_lock``, and ``deliver()``.

        Returns:
            LockoutAttemptOutput: Remaining attempts, lockout flag,
                ``reference_id``, and ``unlock_token`` when locked.

        Raises:
            RuntimeError: ``input_data`` is not a ``LockoutAttemptInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, LockoutAttemptInput):
            raise RuntimeError("Invalid service contract")

        reference_id = self._resolve_reference_id(input_data)
        input_data.reference_id = reference_id
        key = self.cache_key(
            input_data.identifier,
            namespace=input_data.namespace,
            suffix="attempts",
        )
        attempts = cache.get(key, 0) + 1

        if attempts >= input_data.max_attempts:
            cache.delete(key)
            cache.set(
                self.cache_key(
                    input_data.identifier,
                    namespace=input_data.namespace,
                    suffix="locked",
                ),
                True,
                timeout=input_data.lockout_timeout,
            )
            return self.lock_target(
                input_data,
                log_key=log_key,
                on_lock=on_lock,
                deliver=deliver,
                delivery_callable=delivery_callable,
                delivery_kwargs=delivery_kwargs,
                **kwargs,
            )

        cache.set(key, attempts, timeout=input_data.attempt_timeout)
        remaining = max(0, input_data.max_attempts - attempts)
        output = self.ATTEMPT_OUTPUT_CONTRACT(
            remaining_attempts=remaining,
            is_locked=False,
            reference_id=reference_id,
            event="failed_attempt",
        )
        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=self._redact_attempt_input_for_log(input_data),
            output=self._redact_attempt_output_for_log(output),
            idempotency_key=f"{reference_id}:attempt:{attempts}",
        )
        return output

    def lock_target(
        self,
        input_data: LockoutAttemptInput,
        *,
        log_key: str | None = None,
        on_lock: typing.Callable[..., dict[str, Any] | None] | None = None,
        deliver: bool = False,
        delivery_callable: typing.Callable[..., Any] | None = None,
        delivery_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> LockoutAttemptOutput:
        """
        Clear OTP cache, store a one-time unlock token, invoke caller lockout hook,
        and optionally notify the user through ``BaseOTPService.deliver()``.

        Does not touch any database model. The caller supplies ``on_lock`` (or
        listens to ``pre_otp_lockout`` / ``post_otp_lockout``) to perform
        domain-level state updates such as deactivating a user.

        If ``on_lock`` returns a ``dict``, its keys are merged into
        ``delivery_data`` when calling ``BaseOTPService.deliver()`` (for example
        ``{"recipient_email": user.email, "user_id": str(user.pk)}``).

        Side effects:
        - Clears cached OTP hash/attempts while keeping ``ref`` alive.
        - Stores one-time unlock token payload ``{"identifier", "reference_id"}``
          in ``cache`` with TTL ``lockout_timeout``.
        - Sends ``pre_otp_lockout`` and ``post_otp_lockout`` signals.
        - Calls ``on_lock`` when supplied.
        - Invokes ``delivery_callable`` via ``deliver()`` when ``deliver`` is True.
        - Queues a redacted append-only service log when ``log_key`` is supplied.

        Args:
            input_data (LockoutAttemptInput): Validated lockout policy contract.
            log_key (str, optional): Registered destination log model key.
            on_lock (Callable, optional): Caller callback responsible for
                locking its domain record. Receives ``identifier``,
                ``unlock_token``, ``reference_id``, and ``**kwargs``.
            deliver (bool, optional): Notify the target through ``deliver()``
                after locking. Defaults to False.
            delivery_callable (Callable, optional): Transport callable invoked via
                ``BaseOTPService.deliver()`` when ``deliver`` is True.
            delivery_kwargs (dict[str, Any], optional): Base delivery arguments
                such as ``template_key``.
            **kwargs (Any): Extra keyword arguments forwarded to signals,
                ``on_lock``, and ``deliver()``.

        Returns:
            LockoutAttemptOutput: Lockout state, ``reference_id``, and ``unlock_token``.

        Raises:
            RuntimeError: ``input_data`` is not a ``LockoutAttemptInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, LockoutAttemptInput):
            raise RuntimeError("Invalid service contract")

        reference_id = self._resolve_reference_id(input_data)
        input_data.reference_id = reference_id

        pre_otp_lockout.send(sender=self, input_data=input_data, **kwargs)

        if input_data.otp_namespace:
            self.clear_otp_cache(
                input_data.identifier,
                namespace=input_data.otp_namespace,
                clear_ref=False,
            )

        unlock_token = secrets.token_urlsafe(32)
        cache.set(
            self.cache_key(
                unlock_token,
                namespace=input_data.namespace,
                suffix="unlock_token",
            ),
            {
                "identifier": input_data.identifier,
                "reference_id": reference_id,
            },
            timeout=input_data.lockout_timeout,
        )

        hook_data: dict[str, Any] = {}
        if on_lock is not None:
            result = on_lock(
                identifier=input_data.identifier,
                unlock_token=unlock_token,
                reference_id=reference_id,
                **kwargs,
            )
            if isinstance(result, dict):
                hook_data = result

        output = self.ATTEMPT_OUTPUT_CONTRACT(
            remaining_attempts=0,
            is_locked=True,
            reference_id=reference_id,
            event="lockout_triggered",
            unlock_token=unlock_token,
        )
        post_otp_lockout.send(
            sender=self, input_data=input_data, output_data=output, **kwargs
        )

        if deliver:
            delivery_data = {
                "identifier": input_data.identifier,
                "unlock_token": unlock_token,
                "reference_id": reference_id,
                **hook_data,
            }
            self.deliver(
                delivery_data=delivery_data,
                delivery_callable=delivery_callable,
                delivery_kwargs=delivery_kwargs,
                **kwargs,
            )

        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=self._redact_attempt_input_for_log(input_data),
            output=self._redact_attempt_output_for_log(output),
            idempotency_key=f"{reference_id}:lockout",
        )
        return output

    def verify_and_unlock(
        self,
        input_data: UnlockInput,
        *,
        log_key: str | None = None,
        on_unlock: typing.Callable[..., Any] | None = None,
        **kwargs: Any,
    ) -> UnlockOutput:
        """
        Verify a one-time unlock token, clear cached lockout state, and invoke
        the caller's unlock hook.

        Does not touch any database model. The caller supplies ``on_unlock`` (or
        listens to ``post_otp_unlock``) to restore domain state (for example
        setting ``user.is_active = True`` and clearing alternate identifier keys).

        Side effects:
        - Deletes the unlock token and attempt/lockout cache keys for the
          stored identifier.
        - Sends ``pre_otp_unlock`` and ``post_otp_unlock`` signals.
        - Calls ``on_unlock`` when supplied.
        - Queues a redacted append-only service log when ``log_key`` is supplied.

        Args:
            input_data (UnlockInput): Validated unlock token contract.
            log_key (str, optional): Registered destination log model key.
            on_unlock (Callable, optional): Caller callback responsible for
                unlocking its domain record. Receives ``identifier``,
                ``reference_id``, and ``**kwargs``.
            **kwargs (Any): Extra keyword arguments forwarded to unlock signals
                and ``on_unlock``.

        Returns:
            UnlockOutput: Unlock success flag, status message, ``identifier``,
                and linked ``reference_id``.

        Raises:
            RuntimeError: ``input_data`` is not an ``UnlockInput`` instance.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, UnlockInput):
            raise RuntimeError("Invalid service contract")

        pre_otp_unlock.send(sender=self, input_data=input_data, **kwargs)

        if not input_data.token:
            return self.UNLOCK_OUTPUT_CONTRACT(
                success=False,
                message=str(_("Invalid or missing unlock token.")),
                reference_id=input_data.reference_id or str(uuid.uuid4()),
                event="unlock_failed",
            )

        token_key = self.cache_key(
            input_data.token,
            namespace=input_data.namespace,
            suffix="unlock_token",
        )
        token_payload = cache.get(token_key)
        if not token_payload:
            return self.UNLOCK_OUTPUT_CONTRACT(
                success=False,
                message=str(DEFAULT_UNLOCK_FAILURE_MSG),
                reference_id=input_data.reference_id or str(uuid.uuid4()),
                event="unlock_failed",
            )

        identifier = token_payload["identifier"]
        linked_ref = input_data.reference_id or token_payload["reference_id"]
        input_data.reference_id = linked_ref

        cache.delete(token_key)
        self.clear_attempts(identifier, namespace=input_data.namespace)

        if on_unlock is not None:
            on_unlock(
                identifier=identifier,
                reference_id=linked_ref,
                **kwargs,
            )

        output = self.UNLOCK_OUTPUT_CONTRACT(
            success=True,
            message=str(_("Account successfully unlocked. You may now sign in.")),
            identifier=identifier,
            reference_id=linked_ref,
            event="account_unlocked",
        )
        post_otp_unlock.send(
            sender=self, input_data=input_data, output_data=output, **kwargs
        )
        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=self._redact_unlock_input_for_log(input_data),
            output=self._redact_unlock_output_for_log(output),
            idempotency_key=f"{linked_ref}:unlock",
        )
        return output

    @staticmethod
    def _redact_attempt_input_for_log(
        input_data: LockoutAttemptInput,
    ) -> LockoutAttemptInput:
        """
        Return a copy of ``input_data`` with the raw identifier removed.
        """
        return dataclasses.replace(input_data, identifier="")

    @staticmethod
    def _redact_attempt_output_for_log(
        output: LockoutAttemptOutput,
    ) -> LockoutAttemptOutput:
        """
        Return a copy of ``output`` with ``unlock_token`` removed.
        """
        return dataclasses.replace(output, unlock_token=None)

    @staticmethod
    def _redact_unlock_input_for_log(input_data: UnlockInput) -> UnlockInput:
        """
        Return a copy of ``input_data`` with the raw unlock token removed.
        """
        return dataclasses.replace(input_data, token="")

    @staticmethod
    def _redact_unlock_output_for_log(output: UnlockOutput) -> UnlockOutput:
        """
        Return a copy of ``output`` with ``identifier`` removed.
        """
        return dataclasses.replace(output, identifier="")
