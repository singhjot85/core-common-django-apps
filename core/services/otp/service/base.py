"""
Shared base class for OTP send, verification, and lockout services.
"""

import hashlib
import hmac
import logging
import secrets
import typing

from django.conf import settings
from django.core.cache import cache
from django.db import connection

from core.services.base import BaseService
from core.services.otp.contracts import OTPChannelTypes
from core.services.otp.signals import post_otp_deliver, pre_otp_deliver

LOGGER = logging.getLogger(__name__)


class BaseOTPService(BaseService):
    """
    Provide shared cache-key building, HMAC hashing, server-side ``reference_id``
    correlation, and delivery hook helpers for OTP sub-services.

    Identifier normalization belongs to the dataclass contracts in
    ``core.services.otp.contracts`` so services can trust incoming values.
    """

    OTP_CHANNEL_TYPES = OTPChannelTypes

    @classmethod
    def cache_key(
        cls,
        identifier: str,
        *,
        namespace: str = "otp",
        suffix: str = "",
    ) -> str:
        """
        Build a schema- and namespace-isolated cache key.

        All OTP and lockout cache keys share the format
        ``{schema}:{namespace}[_{suffix}]:{identifier}``.

        Args:
            identifier (str): Already-normalized identifier or token from a
                service contract.
            namespace (str, optional): Cache key namespace prefix. Defaults to
                ``"otp"``.
            suffix (str, optional): Key purpose qualifier such as
                ``"attempts"``, ``"ref"``, ``"lock"``, ``"locked"``, or
                ``"unlock_token"``. Omitted when empty.

        Returns:
            str: Fully qualified cache key.
        """
        prefix = f"{namespace}_{suffix}" if suffix else namespace
        return f"{connection.schema_name}:{prefix}:{identifier}"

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
        secret = settings.SECRET_KEY.encode("utf-8")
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
        reference_id: str | None = None,
    ) -> None:
        """
        Store the hashed OTP code, optional ``reference_id``, and reset attempts.

        Keeping ``reference_id`` in server-side cache allows subsequent
        ``verify`` and ``lockout`` events to link back to the original send
        event in append-only logs without trusting clients to round-trip it.

        Side effects:
        - Writes hashed OTP to ``cache`` with TTL ``timeout``.
        - Writes ``reference_id`` under the ``ref`` suffix when supplied.
        - Deletes any existing failed attempt counter key for ``identifier``.

        Args:
            identifier (str): Normalized recipient email or phone number.
            code (str): Plaintext OTP code to hash and store.
            timeout (int): Cache expiration duration in seconds.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.
            reference_id (str, optional): Correlation ID for append-only OTP logs.
        """
        cache.set(
            cls.cache_key(identifier, namespace=namespace),
            cls.hash_code(code),
            timeout=timeout,
        )
        if reference_id:
            cache.set(
                cls.cache_key(identifier, namespace=namespace, suffix="ref"),
                reference_id,
                timeout=timeout,
            )
        cache.delete(cls.cache_key(identifier, namespace=namespace, suffix="attempts"))

    @classmethod
    def get_reference_id(
        cls,
        identifier: str,
        *,
        namespace: str = "otp",
    ) -> str | None:
        """
        Return the active cached ``reference_id`` for ``identifier``, if any.

        Args:
            identifier (str): Normalized recipient email or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.

        Returns:
            str | None: Cached correlation ID or ``None`` when absent/expired.
        """
        return cache.get(cls.cache_key(identifier, namespace=namespace, suffix="ref"))

    @classmethod
    def clear_otp_cache(
        cls,
        identifier: str,
        *,
        namespace: str = "otp",
        clear_ref: bool = False,
    ) -> None:
        """
        Evict cached OTP hash and failed attempt counter for an identifier.

        The cached ``reference_id`` is preserved by default so downstream
        lockout/unlock log events can still reference the originating send.

        Side effects:
        - Deletes OTP hash and attempt counter keys from ``cache``.
        - Deletes the ``ref`` key only when ``clear_ref`` is True.

        Args:
            identifier (str): Normalized recipient email or phone number.
            namespace (str, optional): Cache key namespace prefix. Defaults to ``"otp"``.
            clear_ref (bool, optional): Also remove the cached ``reference_id``.
                Defaults to False.
        """
        cache.delete(cls.cache_key(identifier, namespace=namespace))
        cache.delete(cls.cache_key(identifier, namespace=namespace, suffix="attempts"))
        if clear_ref:
            cache.delete(cls.cache_key(identifier, namespace=namespace, suffix="ref"))

    def deliver(
        self,
        delivery_data: dict[str, typing.Any],
        delivery_callable: typing.Callable[..., typing.Any],
        delivery_kwargs: dict[str, typing.Any] | None = None,
        **kwargs: typing.Any,
    ) -> typing.Any:
        """
        Invoke a caller-supplied delivery callable wrapped with lifecycle signals.

        Merges ``delivery_kwargs``, ``kwargs``, and ``delivery_data`` into a new
        dictionary without mutating the caller's ``delivery_kwargs``.

        Side effects:
        - Sends ``pre_otp_deliver`` before invoking ``delivery_callable``.
        - Calls ``delivery_callable`` with the merged keyword arguments.
        - Sends ``post_otp_deliver`` with ``response`` after delivery returns.

        Args:
            delivery_data (dict[str, Any]): Payload generated by the OTP action
                (for example ``{"code": code}`` or ``{"unlock_token": token}``).
            delivery_callable (Callable): Transport function responsible for
                sending the notification (email, SMS, etc.).
            delivery_kwargs (dict[str, Any], optional): Base keyword arguments
                for ``delivery_callable`` (such as ``template_key``).
            **kwargs (Any): Additional keyword arguments forwarded to both the
                signals and ``delivery_callable``.

        Returns:
            Any: Return value produced by ``delivery_callable``.

        Raises:
            RuntimeError: ``delivery_callable`` is missing or not callable.
        """
        if not callable(delivery_callable):
            raise RuntimeError("Delivery provider is not valid.")

        merged_kwargs = {
            **(delivery_kwargs or {}),
            **kwargs,
            **delivery_data,
        }

        pre_otp_deliver.send(sender=self, delivery_data=delivery_data, **merged_kwargs)
        response = delivery_callable(**merged_kwargs)
        post_otp_deliver.send(sender=self, response=response, **merged_kwargs)
        return response
