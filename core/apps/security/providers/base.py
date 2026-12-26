"""
Abstract base contract and shared helpers for Key Encryption Key (KEK) providers.

Concrete providers (such as ``EnvironmentKeyProvider`` or a future AWS KMS
adapter) inherit from ``BaseKeyProvider`` and register themselves in
``core.apps.security.registry.key_provider_registry``.
"""

import base64
import binascii
from abc import ABC, abstractmethod

from core.apps.security.constants import DEK_BYTES
from core.apps.security.exceptions import KeyProviderError


class BaseKeyProvider(ABC):
    """
    Wrap and unwrap per-schema Data Encryption Keys using an external or local KEK.

    Provides shared validation and strict base64 helpers so concrete providers
    only implement KEK resolution and the wrapping/unwrapping operation itself.

    Attributes:
        provider_type (str): Registry key identifying this provider backend
            (from ``KeyProviderType``).
    """

    provider_type: str

    @abstractmethod
    def wrap_key(self, raw_dek: bytes, provider_key_id: str) -> str:
        """
        Encrypt and encode a raw DEK using the KEK identified by ``provider_key_id``.

        Args:
            raw_dek (bytes): Raw 32-byte Data Encryption Key material.
            provider_key_id (str): Identifier or version of the wrapping KEK.

        Returns:
            str: Provider-specific wrapped DEK string safe for database storage.

        Raises:
            KeyProviderError: When the DEK, KEK, or provider call is invalid.
        """

    @abstractmethod
    def unwrap_key(self, wrapped_dek: str, provider_key_id: str) -> bytes:
        """
        Decode and decrypt a wrapped DEK using the KEK identified by ``provider_key_id``.

        Args:
            wrapped_dek (str): Stored wrapped DEK envelope from ``SecurityKey``.
            provider_key_id (str): Identifier or version of the wrapping KEK.

        Returns:
            bytes: Unwrapped raw 32-byte Data Encryption Key material.

        Raises:
            KeyProviderError: When the envelope, KEK, or authentication tag is invalid.
        """

    @staticmethod
    def validate_dek_bytes(raw_dek: bytes) -> None:
        """
        Ensure raw DEK material is a ``bytes`` object of exact length ``DEK_BYTES``.

        Args:
            raw_dek (bytes): Candidate raw Data Encryption Key bytes.

        Raises:
            KeyProviderError: When ``raw_dek`` is not ``bytes`` or has the wrong length.
        """
        if not isinstance(raw_dek, bytes) or len(raw_dek) != DEK_BYTES:
            raise KeyProviderError(f"DEK material must be exactly {DEK_BYTES} bytes.")

    @staticmethod
    def decode_base64_strict(encoded: str, *, label: str) -> bytes:
        """
        Decode a standard ASCII base64 string with strict alphabet validation.

        Rejects non-ASCII characters, whitespace, or invalid padding so malformed
        secrets fail closed rather than silently decoding truncated bytes.

        Args:
            encoded (str): Base64-encoded string to decode.
            label (str): Human-readable description used in error messages.

        Returns:
            bytes: Decoded raw byte payload.

        Raises:
            KeyProviderError: When ``encoded`` is not valid strict base64.
        """
        try:
            return base64.b64decode(encoded.encode("ascii"), validate=True)
        except (ValueError, binascii.Error) as exc:
            raise KeyProviderError(f"Malformed base64 {label}.") from exc

    @staticmethod
    def encode_urlsafe_base64(payload: bytes) -> str:
        """
        Encode binary bytes into an ASCII URL-safe base64 string.

        Args:
            payload (bytes): Raw bytes to encode.

        Returns:
            str: URL-safe base64 token suitable for embedding in text envelopes.
        """
        return base64.urlsafe_b64encode(payload).decode("ascii")

    @staticmethod
    def decode_urlsafe_base64(token: str, *, label: str) -> bytes:
        """
        Decode a URL-safe ASCII base64 token with strict alphabet validation.

        Args:
            token (str): URL-safe base64 string to decode.
            label (str): Human-readable description used in error messages.

        Returns:
            bytes: Decoded raw byte payload.

        Raises:
            KeyProviderError: When ``token`` is not valid URL-safe base64.
        """
        try:
            return base64.b64decode(
                token.encode("ascii"),
                altchars=b"-_",
                validate=True,
            )
        except (ValueError, binascii.Error) as exc:
            raise KeyProviderError(f"Malformed base64 {label}.") from exc
