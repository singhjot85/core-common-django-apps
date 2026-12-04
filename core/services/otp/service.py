"""
Unified channel-switching OTP generation, delivery, and verification service.
"""

import hashlib
import hmac
import logging
import secrets
import traceback
from typing import Any, Callable

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils.translation import gettext_lazy as _
from phonenumber_field.phonenumber import to_python

from core.services.base import BaseService
from core.services.email import EmailInput, get_email_service
from core.services.otp.adapters import (
    LoggingOTPServiceLogAdapter,
    OTPServiceLogAdapter,
)
from core.services.otp.contracts import (
    OTPSendInput,
    OTPSendOutput,
    OTPVerifyInput,
    OTPVerifyOutput,
)
from core.services.sms import SMSInput, get_sms_service

LOGGER = logging.getLogger(__name__)

ExistenceChecker = Callable[[str, str], bool]


class OTPService(BaseService):
    """
    Singular domain-agnostic OTP service that switches between ``EmailService``
    and ``SMSService`` based on input ``channel`` (``"email"`` vs ``"phone"``/``"sms"``).

    Owns secure numeric generation, HMAC-SHA256 cache storage, attempt throttling,
    and channel dispatch delegation without coupling to ``core.apps.*``.
    """

    SERVICE_KEY = "otp"  # pragma: allowlist secret

    def __init__(
        self,
        log_adapter: OTPServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the unified OTP service with an optional log adapter.

        Args:
            log_adapter (OTPServiceLogAdapter, optional): Default log adapter.
                Defaults to ``LoggingOTPServiceLogAdapter``.
            **kwargs (Any): Optional ``BaseService`` context arguments.
        """
        super().__init__(
            log_adapter=log_adapter or LoggingOTPServiceLogAdapter(),
            **kwargs,
        )

    @staticmethod
    def _clean_identifier(identifier: str, channel: str | None = None) -> str:
        clean = (str(identifier) if identifier is not None else "").strip()
        if channel in {"phone", "sms"} or (
            channel is None and clean and "@" not in clean
        ):
            phone = to_python(clean)
            if phone and phone.is_valid():
                return phone.as_e164
        return clean.lower()

    @classmethod
    def make_cache_key(cls, identifier: str, namespace: str = "otp") -> str:
        """Build schema- and namespace-isolated cache key for the hashed OTP."""
        clean = cls._clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}:{clean}"

    @classmethod
    def make_attempts_key(cls, identifier: str, namespace: str = "otp") -> str:
        """Build schema- and namespace-isolated cache key for failed OTP attempts."""
        clean = cls._clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}_attempts:{clean}"

    @classmethod
    def cache_lock_key(cls, identifier: str, namespace: str = "otp") -> str:
        """Build schema- and namespace-isolated cache lock key for OTP tasks."""
        clean = cls._clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}_lock:{clean}"

    @staticmethod
    def generate_code(length: int = 6) -> str:
        """Generate a cryptographically secure numeric OTP string."""
        return "".join(secrets.choice("0123456789") for _ in range(length))

    @staticmethod
    def hash_code(code: str) -> str:
        """Hash an OTP code using HMAC-SHA256 keyed by ``settings.SECRET_KEY``."""
        secret = getattr(settings, "SECRET_KEY", "core-secret").encode("utf-8")
        return hmac.new(
            secret, code.strip().encode("utf-8"), hashlib.sha256
        ).hexdigest()

    @classmethod
    def set_otp_cache(
        cls,
        identifier: str,
        code: str,
        timeout: int,
        *,
        namespace: str = "otp",
    ) -> None:
        """Store hashed OTP code in cache and reset verification attempt counter."""
        cache.set(
            cls.make_cache_key(identifier, namespace=namespace),
            cls.hash_code(code),
            timeout=timeout,
        )
        cache.delete(cls.make_attempts_key(identifier, namespace=namespace))

    @classmethod
    def clear_otp_cache(cls, identifier: str, *, namespace: str = "otp") -> None:
        """Evict cached OTP hash and attempt counter for an identifier."""
        cache.delete(cls.make_cache_key(identifier, namespace=namespace))
        cache.delete(cls.make_attempts_key(identifier, namespace=namespace))

    @staticmethod
    def build_message(code: str, timeout: int) -> str:
        """Construct default OTP notification text from code and TTL."""
        return (
            f"Your verification code is: {code}. It expires in {timeout // 60} minutes."
        )

    def _deliver_via_channel(
        self,
        input_data: OTPSendInput,
        *,
        clean_recipient: str,
        code: str,
        message: str,
        email_backend_class: Any = None,
        sms_backend_class: Any = None,
        default_from_email: str | None = None,
        email_template_renderer: Any = None,
        sms_template_renderer: Any = None,
        email_log_adapter: Any = None,
        sms_log_adapter: Any = None,
        email_mock: bool | None = None,
        sms_mock: bool | None = None,
    ) -> bool:
        """
        Switch between ``EmailService`` and ``SMSService`` based on ``input_data.channel``.
        """
        channel = (input_data.channel or "").strip().lower()
        context = {"code": code, **input_data.context}

        if channel == "email":
            service_kwargs = {"mock": email_mock} if email_mock is not None else {}
            email_service = get_email_service(**service_kwargs)
            output = email_service.send(
                EmailInput(
                    to=clean_recipient,
                    subject=input_data.subject,
                    plain_body=message,
                    template_key=input_data.template_key,
                    context=context,
                    extra=input_data.extra,
                ),
                backend_class=email_backend_class,
                default_from_email=default_from_email,
                template_renderer=email_template_renderer,
                log_adapter=email_log_adapter,
            )
            return output.success

        if channel in {"phone", "sms"}:
            service_kwargs = {"mock": sms_mock} if sms_mock is not None else {}
            sms_service = get_sms_service(**service_kwargs)
            output = sms_service.send(
                SMSInput(
                    to=clean_recipient,
                    message=message,
                    template_key=input_data.template_key,
                    context=context,
                    extra=input_data.extra,
                ),
                backend_class=sms_backend_class,
                template_renderer=sms_template_renderer,
                log_adapter=sms_log_adapter,
            )
            return output.success

        raise ValueError(f"Unsupported OTP delivery channel: {input_data.channel}")

    def send_otp(
        self,
        input_data: OTPSendInput,
        *,
        existence_checker: ExistenceChecker | None = None,
        email_backend_class: Any = None,
        sms_backend_class: Any = None,
        default_from_email: str | None = None,
        email_template_renderer: Any = None,
        sms_template_renderer: Any = None,
        email_log_adapter: Any = None,
        sms_log_adapter: Any = None,
        email_mock: bool | None = None,
        sms_mock: bool | None = None,
        log_adapter: OTPServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> OTPSendOutput:
        """
        Generate, cache, and dispatch an OTP code via the selected delivery channel.
        """
        channel = (input_data.channel or "").strip().lower()
        clean_recipient = self._clean_identifier(input_data.identifier, channel=channel)
        adapter = log_adapter or self.log_adapter

        LOGGER.info(
            "Generating OTP recipient=%s channel=%s purpose=%s namespace=%s",
            clean_recipient,
            channel,
            input_data.purpose,
            input_data.namespace,
        )

        try:
            if channel not in {"email", "phone", "sms"}:
                raise ValueError(
                    f"Unsupported OTP delivery channel: {input_data.channel}"
                )

            if (
                input_data.purpose == "login"
                and existence_checker is not None
                and not existence_checker(clean_recipient, channel)
            ):
                raise ValueError(f"No user found for identifier: {clean_recipient}")

            code = self.generate_code(length=input_data.length)
            self.set_otp_cache(
                clean_recipient,
                code,
                timeout=input_data.expiry_seconds,
                namespace=input_data.namespace,
            )
            message = input_data.message or self.build_message(
                code=code, timeout=input_data.expiry_seconds
            )

            delivered = self._deliver_via_channel(
                input_data,
                clean_recipient=clean_recipient,
                code=code,
                message=message,
                email_backend_class=email_backend_class,
                sms_backend_class=sms_backend_class,
                default_from_email=default_from_email,
                email_template_renderer=email_template_renderer,
                sms_template_renderer=sms_template_renderer,
                email_log_adapter=email_log_adapter,
                sms_log_adapter=sms_log_adapter,
                email_mock=email_mock,
                sms_mock=sms_mock,
            )
            if not delivered:
                raise RuntimeError(f"Failed to deliver OTP via {channel}")

            output = OTPSendOutput(
                success=True,
                identifier=clean_recipient,
                channel=channel,
                purpose=input_data.purpose,
            )
            adapter.record_otp_sent(input_data, output, **adapter_kwargs)
            return output
        except Exception as exc:
            LOGGER.exception(
                "Failed to send OTP to %s via %s: %s", clean_recipient, channel, exc
            )
            output = OTPSendOutput(
                success=False,
                identifier=clean_recipient,
                channel=channel,
                purpose=input_data.purpose,
                message=str(exc)[:255],
                traceback=traceback.format_exc(),
            )
            adapter.record_otp_failed(input_data, output, **adapter_kwargs)
            return output

    def verify_otp(
        self,
        input_data: OTPVerifyInput,
        *,
        log_adapter: OTPServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> OTPVerifyOutput:
        """
        Verify a submitted OTP code against cache with attempt throttling.
        """
        clean_id = self._clean_identifier(input_data.identifier)
        cache_key = self.make_cache_key(clean_id, namespace=input_data.namespace)
        attempts_key = self.make_attempts_key(clean_id, namespace=input_data.namespace)

        stored_hash = cache.get(cache_key)
        if not stored_hash:
            return OTPVerifyOutput(
                valid=False,
                identifier=clean_id,
                message=str(_("OTP has expired.")),
            )

        attempts = cache.get(attempts_key, 0)
        if attempts >= input_data.max_attempts:
            cache.delete(cache_key)
            cache.delete(attempts_key)
            return OTPVerifyOutput(
                valid=False,
                identifier=clean_id,
                message=str(_("Too many failed attempts. Please request a new OTP.")),
            )

        expected_hash = self.hash_code(input_data.code)
        if hmac.compare_digest(stored_hash, expected_hash):
            cache.delete(cache_key)
            cache.delete(attempts_key)
            output = OTPVerifyOutput(
                valid=True,
                identifier=clean_id,
                message=str(_("OTP verified successfully.")),
            )
            adapter = log_adapter or self.log_adapter
            adapter.record_otp_verified(input_data, output, **adapter_kwargs)
            return output

        cache.set(
            attempts_key,
            attempts + 1,
            timeout=input_data.expiry_seconds,
        )
        return OTPVerifyOutput(
            valid=False,
            identifier=clean_id,
            message=str(_("Invalid OTP code.")),
        )
