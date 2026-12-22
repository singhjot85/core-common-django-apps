"""
Dedicated authentication lockout and unlock-token service for non-OTP auth flows.
"""

import dataclasses
import secrets
import typing
import uuid
from typing import Any

from django.core.cache import cache
from django.db import connection
from django.utils.translation import gettext_lazy as _

from core.services.auth_lockout.contracts import (
    AuthLockoutAttemptInput,
    AuthLockoutAttemptOutput,
    AuthUnlockInput,
    AuthUnlockOutput,
    normalize_auth_identifier,
)
from core.services.auth_lockout.signals import (
    post_auth_lockout,
    post_auth_unlock,
    pre_auth_lockout,
    pre_auth_unlock,
)
from core.services.base import BaseService
from core.services.logging import queue_service_log

DEFAULT_UNLOCK_FAILURE_MSG = _("The unlock link is invalid or has expired.")


class AuthLockoutService(BaseService):
    """
    Track failed authentication attempts, enforce cache lockouts, and verify
    one-time unlock tokens independently of OTP services.

    This service never queries or mutates caller models directly. Domain-level
    updates (such as deactivating the user and revoking active sessions/JWT
    tokens) belong to the caller via ``on_lock`` / ``on_unlock`` callbacks or
    lifecycle signals.
    """

    service_label = "CoreAuthLockoutService"
    INPUT_CONTRACT = AuthLockoutAttemptInput
    OUTPUT_CONTRACT = AuthLockoutAttemptOutput
    UNLOCK_INPUT_CONTRACT = AuthUnlockInput
    UNLOCK_OUTPUT_CONTRACT = AuthUnlockOutput

    @classmethod
    def cache_key(
        cls,
        identifier: str,
        *,
        namespace: str = "auth",
        suffix: str = "",
    ) -> str:
        """
        Build a schema- and namespace-isolated cache key.
        """
        prefix = f"{namespace}_{suffix}" if suffix else namespace
        return f"{connection.schema_name}:{prefix}:{identifier}"

    @classmethod
    def is_locked(cls, identifier: Any, *, namespace: str = "auth") -> bool:
        """
        Return True if ``identifier`` currently has an active lockout flag in cache.
        """
        clean = normalize_auth_identifier(identifier)
        return bool(
            cache.get(cls.cache_key(clean, namespace=namespace, suffix="locked"))
        )

    @classmethod
    def clear_attempts(cls, identifier: Any, *, namespace: str = "auth") -> None:
        """
        Clear cached failed attempt counter and lockout flag for ``identifier``.
        """
        clean = normalize_auth_identifier(identifier)
        cache.delete(cls.cache_key(clean, namespace=namespace, suffix="attempts"))
        cache.delete(cls.cache_key(clean, namespace=namespace, suffix="locked"))

    def record_failed_attempt(
        self,
        input_data: AuthLockoutAttemptInput,
        *,
        log_key: str | None = None,
        on_lock: typing.Callable[..., dict[str, Any] | None] | None = None,
        deliver: bool = False,
        delivery_callable: typing.Callable[..., Any] | None = None,
        delivery_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> AuthLockoutAttemptOutput:
        """
        Increment the failed attempt counter and trigger lockout when exhausted.

        Side effects:
        - Updates attempt counter in ``cache``, or deletes it, sets the lockout
          flag, and delegates to ``lock()`` once ``max_attempts`` is reached.
        - Queues a redacted service log when ``log_key`` is supplied.

        Raises:
            RuntimeError: ``input_data`` is not an ``AuthLockoutAttemptInput``.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, AuthLockoutAttemptInput):
            raise RuntimeError("Invalid service contract")

        reference_id = input_data.reference_id or str(uuid.uuid4())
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
            return self.lock(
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
        output = self.OUTPUT_CONTRACT(
            remaining_attempts=remaining,
            is_locked=False,
            reference_id=reference_id,
            event="failed_attempt",
        )
        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=dataclasses.replace(input_data, identifier=""),
            output=dataclasses.replace(output, unlock_token=None),
            idempotency_key=f"{reference_id}:attempt:{attempts}",
        )
        return output

    def lock(
        self,
        input_data: AuthLockoutAttemptInput,
        *,
        log_key: str | None = None,
        on_lock: typing.Callable[..., dict[str, Any] | None] | None = None,
        deliver: bool = False,
        delivery_callable: typing.Callable[..., Any] | None = None,
        delivery_kwargs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> AuthLockoutAttemptOutput:
        """
        Issue a one-time unlock token, invoke ``on_lock``, and optionally notify.

        Side effects:
        - Stores ``{"identifier", "reference_id"}`` under the unlock token cache key.
        - Sends ``pre_auth_lockout`` and ``post_auth_lockout`` signals.
        - Invokes ``on_lock`` (caller deactivates user and revokes active sessions).
        - Invokes ``delivery_callable`` when ``deliver`` is True.
        - Queues a redacted service log when ``log_key`` is supplied.

        Raises:
            RuntimeError: ``input_data`` is not an ``AuthLockoutAttemptInput``.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, AuthLockoutAttemptInput):
            raise RuntimeError("Invalid service contract")

        reference_id = input_data.reference_id or str(uuid.uuid4())
        input_data.reference_id = reference_id

        pre_auth_lockout.send(sender=self, input_data=input_data, **kwargs)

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

        output = self.OUTPUT_CONTRACT(
            remaining_attempts=0,
            is_locked=True,
            reference_id=reference_id,
            event="lockout_triggered",
            unlock_token=unlock_token,
        )
        post_auth_lockout.send(
            sender=self, input_data=input_data, output_data=output, **kwargs
        )

        if deliver:
            if not callable(delivery_callable):
                raise RuntimeError("Delivery provider is not valid.")
            merged_kwargs = {
                **(delivery_kwargs or {}),
                **kwargs,
                "identifier": input_data.identifier,
                "unlock_token": unlock_token,
                "reference_id": reference_id,
                **hook_data,
            }
            delivery_callable(**merged_kwargs)

        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=dataclasses.replace(input_data, identifier=""),
            output=dataclasses.replace(output, unlock_token=None),
            idempotency_key=f"{reference_id}:lockout",
        )
        return output

    def verify_and_unlock(
        self,
        input_data: AuthUnlockInput,
        *,
        log_key: str | None = None,
        on_unlock: typing.Callable[..., Any] | None = None,
        **kwargs: Any,
    ) -> AuthUnlockOutput:
        """
        Verify a one-time unlock token, clear cached lockout state, and invoke
        the caller's ``on_unlock`` callback.

        Side effects:
        - Deletes unlock token and attempt/lockout cache keys.
        - Sends ``pre_auth_unlock`` and ``post_auth_unlock`` signals.
        - Calls ``on_unlock`` when supplied.
        - Queues a redacted service log when ``log_key`` is supplied.

        Raises:
            RuntimeError: ``input_data`` is not an ``AuthUnlockInput``.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, AuthUnlockInput):
            raise RuntimeError("Invalid service contract")

        pre_auth_unlock.send(sender=self, input_data=input_data, **kwargs)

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
        post_auth_unlock.send(
            sender=self, input_data=input_data, output_data=output, **kwargs
        )
        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=dataclasses.replace(input_data, token=""),
            output=dataclasses.replace(output, identifier=""),
            idempotency_key=f"{linked_ref}:unlock",
        )
        return output
