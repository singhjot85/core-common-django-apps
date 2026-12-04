"""
Domain-agnostic OTP and authentication attempt lockout retention service.
"""

import logging
import secrets
from typing import Any

from django.apps import apps as django_apps
from django.core.cache import cache
from django.db import connection
from django.utils.translation import gettext_lazy as _
from phonenumber_field.phonenumber import to_python

from core.services.base import BaseService
from core.services.otp import get_otp_service
from core.services.otp_lockout.adapters import (
    LoggingOTPLockoutServiceLogAdapter,
    OTPLockoutServiceLogAdapter,
)
from core.services.otp_lockout.contracts import (
    LockoutAttemptInput,
    LockoutAttemptOutput,
    LockoutTargetSpec,
    UnlockInput,
    UnlockOutput,
)

LOGGER = logging.getLogger(__name__)

DEFAULT_UNLOCK_FAILURE_MSG = _("The unlock link is invalid or has expired.")


class OTPLockoutService(BaseService):
    """
    Owns cache-backed attempt tracking, lockout flags, and one-time unlock tokens,
    while delegating target model identification and lock-field mutation to caller-provided
    ``LockoutTargetSpec`` contracts.
    """

    SERVICE_KEY = "otp_lockout"  # pragma: allowlist secret

    def __init__(
        self,
        log_adapter: OTPLockoutServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the lockout service with an optional default log adapter.
        """
        super().__init__(
            log_adapter=log_adapter or LoggingOTPLockoutServiceLogAdapter(),
            **kwargs,
        )

    @staticmethod
    def clean_identifier(identifier: Any) -> str:
        """
        Normalize identifier string (email, username, or E.164 phone) for cache keys.
        """
        clean = (str(identifier) if identifier is not None else "").strip()
        if clean and "@" not in clean:
            phone = to_python(clean)
            if phone and phone.is_valid():
                return phone.as_e164
        return clean.lower()

    @classmethod
    def _attempts_key(cls, identifier: str, namespace: str = "auth") -> str:
        clean = cls.clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}_attempts:{clean}"

    @classmethod
    def _lockout_key(cls, identifier: str, namespace: str = "auth") -> str:
        clean = cls.clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}_locked:{clean}"

    @classmethod
    def _unlock_token_key(cls, token: str, namespace: str = "auth") -> str:
        return f"{connection.schema_name}:{namespace}_unlock_token:{token}"

    @classmethod
    def is_locked(cls, identifier: Any, *, namespace: str = "auth") -> bool:
        """Return True if the identifier is currently locked out in cache."""
        clean = cls.clean_identifier(identifier)
        return bool(cache.get(cls._lockout_key(clean, namespace=namespace)))

    @classmethod
    def clear_attempts(cls, identifier: Any, *, namespace: str = "auth") -> None:
        """Clear attempt counter and lockout cache keys for an identifier."""
        clean = cls.clean_identifier(identifier)
        cache.delete(cls._attempts_key(clean, namespace=namespace))
        cache.delete(cls._lockout_key(clean, namespace=namespace))

    @classmethod
    def _find_target_record(
        cls,
        identifier: str,
        raw_identifier: str,
        target: LockoutTargetSpec | None,
    ) -> Any:
        """Locate the target model instance dynamically using caller-supplied spec."""
        if target is None or not target.model_name:
            return None
        try:
            model_cls = django_apps.get_model(target.model_name, require_ready=False)
            for lookup in target.lookup_fields:
                value = (
                    raw_identifier.strip() if lookup == "phone_number" else identifier
                )
                record = model_cls.objects.filter(**{lookup: value}).first()
                if record is not None:
                    return record
        except Exception as exc:
            LOGGER.debug(
                "Target lookup skipped/failed for model=%s: %s",
                target.model_name,
                exc,
            )
        return None

    def record_failed_attempt(
        self,
        input_data: LockoutAttemptInput,
        *,
        log_adapter: OTPLockoutServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> LockoutAttemptOutput:
        """
        Increment failed attempt counter and trigger lockout when threshold is reached.
        """
        clean = self.clean_identifier(input_data.identifier)
        key = self._attempts_key(clean, namespace=input_data.namespace)
        attempts = cache.get(key, 0) + 1
        adapter = log_adapter or self.log_adapter

        if attempts >= input_data.max_attempts:
            cache.delete(key)
            cache.set(
                self._lockout_key(clean, namespace=input_data.namespace),
                True,
                timeout=input_data.lockout_timeout,
            )
            output = self.lock_target(input_data, log_adapter=adapter, **adapter_kwargs)
            return output

        cache.set(key, attempts, timeout=input_data.attempt_timeout)
        remaining = max(0, input_data.max_attempts - attempts)
        output = LockoutAttemptOutput(
            remaining_attempts=remaining,
            is_locked=False,
        )
        adapter.record_failed_attempt(input_data, output, **adapter_kwargs)
        return output

    def lock_target(
        self,
        input_data: LockoutAttemptInput,
        *,
        log_adapter: OTPLockoutServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> LockoutAttemptOutput:
        """
        Invalidate active OTP cache, mutate caller's target lock field, and issue unlock token.
        """
        clean = self.clean_identifier(input_data.identifier)
        if input_data.otp_namespace:
            get_otp_service().clear_otp_cache(clean, namespace=input_data.otp_namespace)

        locked_pk: str | None = None
        unlock_token: str | None = None
        target_email: str | None = None
        target = input_data.target
        record = self._find_target_record(clean, str(input_data.identifier), target)

        if record is not None and target is not None:
            try:
                setattr(record, target.lock_field, target.lock_value)
                record.save(update_fields=[target.lock_field])
                locked_pk = str(record.pk)
                target_email = getattr(record, target.email_field, None)
                unlock_token = secrets.token_urlsafe(32)
                cache.set(
                    self._unlock_token_key(
                        unlock_token, namespace=input_data.namespace
                    ),
                    locked_pk,
                    timeout=input_data.lockout_timeout,
                )
                LOGGER.warning(
                    "Locked target %s pk=%s (%s) after failed attempts.",
                    target.model_name,
                    locked_pk,
                    clean,
                )
            except Exception as exc:
                LOGGER.error(
                    "Failed to lock target %s pk=%s: %s",
                    target.model_name,
                    getattr(record, "pk", None),
                    exc,
                )

        output = LockoutAttemptOutput(
            remaining_attempts=0,
            is_locked=True,
            locked_record_pk=locked_pk,
            unlock_token=unlock_token,
            target_email=target_email,
        )
        adapter = log_adapter or self.log_adapter
        adapter.record_lockout_triggered(input_data, output, **adapter_kwargs)
        return output

    def verify_and_unlock(
        self,
        input_data: UnlockInput,
        *,
        log_adapter: OTPLockoutServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> UnlockOutput:
        """
        Verify a one-time unlock token, restore target ``lock_field``, and clear cache keys.
        """
        token = (input_data.token or "").strip()
        if not token:
            return UnlockOutput(
                success=False,
                message=str(_("Invalid or missing unlock token.")),
            )

        token_key = self._unlock_token_key(token, namespace=input_data.namespace)
        record_pk = cache.get(token_key)
        if not record_pk:
            return UnlockOutput(
                success=False,
                message=str(DEFAULT_UNLOCK_FAILURE_MSG),
            )

        target = input_data.target
        if target is None or not target.model_name:
            cache.delete(token_key)
            output = UnlockOutput(
                success=True,
                message=str(_("Account successfully unlocked. You may now sign in.")),
                unlocked_record_pk=str(record_pk),
            )
            adapter = log_adapter or self.log_adapter
            adapter.record_account_unlocked(input_data, output, **adapter_kwargs)
            return output

        model_cls = django_apps.get_model(target.model_name, require_ready=False)
        record = model_cls.objects.filter(pk=record_pk).first()
        if record is None:
            LOGGER.error(
                "Target %s not found for pk=%s during unlock",
                target.model_name,
                record_pk,
            )
            return UnlockOutput(
                success=False,
                message=str(DEFAULT_UNLOCK_FAILURE_MSG),
            )

        setattr(record, target.lock_field, target.unlock_value)
        record.save(update_fields=[target.lock_field])
        cache.delete(token_key)

        for field_name in target.identifier_fields:
            raw_val = getattr(record, field_name, None)
            if raw_val:
                val = raw_val.as_e164 if hasattr(raw_val, "as_e164") else str(raw_val)
                self.clear_attempts(val, namespace=input_data.namespace)

        output = UnlockOutput(
            success=True,
            message=str(_("Account successfully unlocked. You may now sign in.")),
            unlocked_record_pk=str(record.pk),
        )
        adapter = log_adapter or self.log_adapter
        adapter.record_account_unlocked(input_data, output, **adapter_kwargs)
        return output
