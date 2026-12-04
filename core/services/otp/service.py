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
from core.services.email import get_email_service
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
from core.services.sms import get_sms_service

LOGGER = logging.getLogger(__name__)

ExistenceChecker = Callable[[str, str], bool]


class OTPService(BaseService):
    """
    Generate, cache, dispatch, and verify OTP codes across email and SMS channels.

    Switches dynamically between ``get_email_service()`` (for ``channel="email"``)
    and ``get_sms_service()`` (for ``channel="phone"`` or ``"sms"``), stores
    HMAC-SHA256 hashed codes in cache under schema- and namespace-scoped keys,
    throttles verification attempts, and records outcomes through ``LOG_ADAPTER``.
    """

    SERVICE_KEY = "otp"  # pragma: allowlist secret
    SEND_INPUT_CONTRACT = OTPSendInput
    SEND_OUTPUT_CONTRACT = OTPSendOutput
    VERIFY_INPUT_CONTRACT = OTPVerifyInput
    VERIFY_OUTPUT_CONTRACT = OTPVerifyOutput
    INPUT_CONTRACT = OTPSendInput
    OUTPUT_CONTRACT = OTPSendOutput
    LOG_ADAPTER = LoggingOTPServiceLogAdapter

    def __init__(
        self,
        log_adapter: OTPServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the unified OTP service with an optional default log adapter.

        Args:
            log_adapter (OTPServiceLogAdapter, optional): Default log adapter.
                Defaults to ``LOG_ADAPTER``.
            **kwargs (Any): Optional ``BaseService`` context arguments.
        """
        super().__init__(log_adapter=log_adapter, **kwargs)

    @staticmethod
    def _clean_identifier(identifier: str, channel: str | None = None) -> str:
        """
        Normalize email addresses (lowercased) or phone numbers (E.164 when valid).
        """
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
        """
        Build a schema- and namespace-isolated cache key for the hashed OTP.

        Args:
            identifier (str): Recipient email or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.

        Returns:
            str: Fully qualified cache key.
        """
        clean = cls._clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}:{clean}"

    @classmethod
    def make_attempts_key(cls, identifier: str, namespace: str = "otp") -> str:
        """
        Build a schema- and namespace-isolated cache key for failed OTP attempts.

        Args:
            identifier (str): Recipient email or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.

        Returns:
            str: Fully qualified attempt counter cache key.
        """
        clean = cls._clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}_attempts:{clean}"

    @classmethod
    def cache_lock_key(cls, identifier: str, namespace: str = "otp") -> str:
        """
        Build a schema- and namespace-isolated cache lock key for OTP worker tasks.

        Args:
            identifier (str): Recipient email or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.

        Returns:
            str: Fully qualified distributed lock key.
        """
        clean = cls._clean_identifier(identifier)
        return f"{connection.schema_name}:{namespace}_lock:{clean}"

    @staticmethod
    def generate_code(length: int = 6) -> str:
        """
        Generate a cryptographically secure numeric OTP string.

        Args:
            length (int, optional): Number of digits in the generated code.
                Defaults to 6.

        Returns:
            str: Zero-padded numeric passcode string.
        """
        return "".join(secrets.choice("0123456789") for _ in range(length))

    @staticmethod
    def hash_code(code: str) -> str:
        """
        Hash an OTP code using HMAC-SHA256 keyed by ``settings.SECRET_KEY``.

        Args:
            code (str): Raw OTP passcode string.

        Returns:
            str: Hex-encoded HMAC-SHA256 digest.
        """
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
        """
        Store the hashed OTP code in cache and reset any prior attempt counter.

        Side effects:
        - Writes hashed OTP to ``cache`` with TTL ``timeout``.
        - Deletes any existing failed attempt counter key for ``identifier``.

        Args:
            identifier (str): Recipient email or phone number.
            code (str): Plaintext OTP code to hash and store.
            timeout (int): Cache expiration duration in seconds.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.
        """
        cache.set(
            cls.make_cache_key(identifier, namespace=namespace),
            cls.hash_code(code),
            timeout=timeout,
        )
        cache.delete(cls.make_attempts_key(identifier, namespace=namespace))

    @classmethod
    def clear_otp_cache(cls, identifier: str, *, namespace: str = "otp") -> None:
        """
        Evict cached OTP hash and failed attempt counter for an identifier.

        Side effects:
        - Deletes both OTP hash and attempt counter keys from ``cache``.

        Args:
            identifier (str): Recipient email or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.
        """
        cache.delete(cls.make_cache_key(identifier, namespace=namespace))
        cache.delete(cls.make_attempts_key(identifier, namespace=namespace))

    @staticmethod
    def build_message(code: str, timeout: int) -> str:
        """
        Construct default OTP notification text from the code and TTL.

        Args:
            code (str): Numeric OTP code.
            timeout (int): Expiration window in seconds.

        Returns:
            str: Human-readable verification message string.
        """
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
        Switch between ``get_email_service()`` and ``get_sms_service()`` based on ``channel``.
        """
        channel = (input_data.channel or "").strip().lower()
        context = {"code": code, **input_data.context}

        if channel == "email":
            service_kwargs = {"mock": email_mock} if email_mock is not None else {}
            email_service = get_email_service(**service_kwargs)
            output = email_service.send(
                email_service.INPUT_CONTRACT(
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
                sms_service.INPUT_CONTRACT(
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
        Generate, cache, and dispatch an OTP code via the requested channel.

        Side effects:
        - Writes hashed OTP to ``cache`` on valid inputs.
        - Dispatches email or SMS through ``get_email_service()`` or ``get_sms_service()``.
        - Invokes ``record_otp_sent`` or ``record_otp_failed`` on ``log_adapter``.

        Args:
            input_data (OTPSendInput): OTP generation and delivery contract.
            existence_checker (ExistenceChecker, optional): Callback verifying
                recipient existence when ``purpose == "login"``.
            email_backend_class (Any, optional): Email backend override.
            sms_backend_class (Any, optional): SMS backend override.
            default_from_email (str, optional): Fallback sender email address.
            email_template_renderer (Any, optional): Email template renderer callable.
            sms_template_renderer (Any, optional): SMS template renderer callable.
            email_log_adapter (Any, optional): Email service log adapter override.
            sms_log_adapter (Any, optional): SMS service log adapter override.
            email_mock (bool, optional): Explicit mock override for email dispatch.
            sms_mock (bool, optional): Explicit mock override for SMS dispatch.
            log_adapter (OTPServiceLogAdapter, optional): Per-call OTP log adapter.
            **adapter_kwargs (Any): Extra metadata forwarded to ``log_adapter``.

        Returns:
            OTPSendOutput: Standardized OTP dispatch outcome dataclass.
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

            output = self.SEND_OUTPUT_CONTRACT(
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
            output = self.SEND_OUTPUT_CONTRACT(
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
        Verify a submitted OTP code against cached HMAC digest with throttling.

        Side effects:
        - Deletes cached OTP and attempt counter on match or max-attempt exhaustion.
        - Increments attempt counter in ``cache`` on mismatch.
        - Invokes ``record_otp_verified`` on ``log_adapter`` when valid.

        Args:
            input_data (OTPVerifyInput): OTP verification payload.
            log_adapter (OTPServiceLogAdapter, optional): Per-call adapter override.
            **adapter_kwargs (Any): Extra metadata forwarded to ``log_adapter``.

        Returns:
            OTPVerifyOutput: Verification validity flag and user-facing status message.
        """
        clean_id = self._clean_identifier(input_data.identifier)
        cache_key = self.make_cache_key(clean_id, namespace=input_data.namespace)
        attempts_key = self.make_attempts_key(clean_id, namespace=input_data.namespace)

        stored_hash = cache.get(cache_key)
        if not stored_hash:
            return self.VERIFY_OUTPUT_CONTRACT(
                valid=False,
                identifier=clean_id,
                message=str(_("OTP has expired.")),
            )

        attempts = cache.get(attempts_key, 0)
        if attempts >= input_data.max_attempts:
            cache.delete(cache_key)
            cache.delete(attempts_key)
            return self.VERIFY_OUTPUT_CONTRACT(
                valid=False,
                identifier=clean_id,
                message=str(_("Too many failed attempts. Please request a new OTP.")),
            )

        expected_hash = self.hash_code(input_data.code)
        if hmac.compare_digest(stored_hash, expected_hash):
            cache.delete(cache_key)
            cache.delete(attempts_key)
            output = self.VERIFY_OUTPUT_CONTRACT(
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
        return self.VERIFY_OUTPUT_CONTRACT(
            valid=False,
            identifier=clean_id,
            message=str(_("Invalid OTP code.")),
        )
