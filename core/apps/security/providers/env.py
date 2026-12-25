"""
Environment/settings-backed KEK provider using AES-256-GCM key wrapping.

Intended for local development and deployments that inject versioned KEKs via
``CORE_SECURITY_SETTINGS["ENV_KEKS"]`` without an external KMS service.
"""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.apps.security import app_settings
from core.apps.security.constants import (
    ENV_WRAP_PREFIX,
    GCM_NONCE_BYTES,
    KEK_BYTES,
    KeyProviderType,
)
from core.apps.security.exceptions import KeyProviderError
from core.apps.security.providers.base import BaseKeyProvider
from core.apps.security.registry import key_provider_registry
from core.utils.registry.class_registry import auto_register


@auto_register(key_provider_registry, key=KeyProviderType.ENV)
class EnvironmentKeyProvider(BaseKeyProvider):
    """
    Wrap and unwrap DEKs with versioned base64-encoded 256-bit KEKs from settings.

    Uses AES-256-GCM with a fresh 96-bit nonce and domain-separated AAD bound to
    the KEK identifier. Every missing, empty, or malformed KEK or wrapped
    payload fails closed with ``KeyProviderError``.

    Wrapped envelope format:
        ``env:v1:<provider_key_id>:<urlsafe_b64(nonce + ciphertext + tag)>``

    Attributes:
        provider_type (str): Always ``KeyProviderType.ENV``.
    """

    provider_type = KeyProviderType.ENV

    def wrap_key(self, raw_dek: bytes, provider_key_id: str) -> str:
        """
        Wrap a 32-byte DEK using the configured AES-256-GCM KEK.

        Args:
            raw_dek (bytes): Raw 32-byte DEK material to wrap.
            provider_key_id (str): Versioned KEK key in ``ENV_KEKS``.

        Returns:
            str: Versioned wrapped DEK envelope safe to store in ``SecurityKey``.

        Raises:
            KeyProviderError:
            - ``raw_dek`` is not exactly 32 bytes.
            - ``provider_key_id`` is missing from ``ENV_KEKS`` or malformed.
        """
        self.validate_dek_bytes(raw_dek)

        kek = self._resolve_kek(provider_key_id)
        nonce = os.urandom(GCM_NONCE_BYTES)
        aad = self._build_wrap_aad(provider_key_id)

        ciphertext = AESGCM(kek).encrypt(nonce, raw_dek, aad)
        token = self.encode_urlsafe_base64(nonce + ciphertext)

        return f"{ENV_WRAP_PREFIX}:{provider_key_id}:{token}"

    def unwrap_key(self, wrapped_dek: str, provider_key_id: str) -> bytes:
        """
        Unwrap a wrapped DEK envelope and verify its KEK identifier and GCM tag.

        Args:
            wrapped_dek (str): Envelope produced by ``wrap_key``.
            provider_key_id (str): Expected KEK identifier matching ``SecurityKey``.

        Returns:
            bytes: Unwrapped raw 32-byte DEK bytes.

        Raises:
            KeyProviderError:
            - ``wrapped_dek`` header or base64 payload is malformed or truncated.
            - Envelope KEK identifier does not match ``provider_key_id``.
            - KEK is missing, wrong, or the GCM authentication tag fails.
        """
        envelope_key_id, payload = self._parse_wrapped_envelope(wrapped_dek)

        if envelope_key_id != provider_key_id:
            raise KeyProviderError(
                f"Wrapped DEK key id '{envelope_key_id}' does not match "
                f"expected '{provider_key_id}'."
            )

        kek = self._resolve_kek(provider_key_id)
        nonce = payload[:GCM_NONCE_BYTES]
        ciphertext = payload[GCM_NONCE_BYTES:]
        aad = self._build_wrap_aad(provider_key_id)

        try:
            raw_dek = AESGCM(kek).decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise KeyProviderError("Failed to unwrap DEK: invalid KEK or tag.") from exc

        self.validate_dek_bytes(raw_dek)
        return raw_dek

    @staticmethod
    def _build_wrap_aad(provider_key_id: str) -> bytes:
        """
        Return domain-separated AAD binding a wrapped DEK to its KEK identifier.
        """
        return f"{ENV_WRAP_PREFIX}:{provider_key_id}".encode()

    @classmethod
    def _resolve_kek(cls, provider_key_id: str) -> bytes:
        """
        Look up and strictly validate a base64-encoded 32-byte KEK from settings.
        """
        if not provider_key_id:
            raise KeyProviderError("ACTIVE_KEK_ID / provider_key_id must not be empty.")

        env_keks = app_settings.ENV_KEKS
        if not isinstance(env_keks, dict):
            raise KeyProviderError(
                "CORE_SECURITY_SETTINGS['ENV_KEKS'] must be a mapping."
            )

        encoded = env_keks.get(provider_key_id)
        if not isinstance(encoded, str) or not encoded.strip():
            raise KeyProviderError(
                f"Missing KEK for provider_key_id '{provider_key_id}'."
            )

        kek = cls.decode_base64_strict(
            encoded,
            label=f"KEK for provider_key_id '{provider_key_id}'",
        )

        if len(kek) != KEK_BYTES:
            raise KeyProviderError(
                f"KEK '{provider_key_id}' must decode to exactly {KEK_BYTES} bytes."
            )

        return kek

    @classmethod
    def _parse_wrapped_envelope(cls, wrapped_dek: str) -> tuple[str, bytes]:
        """
        Parse ``env:v1:<provider_key_id>:<b64_payload>`` into key id and raw bytes.
        """
        if not isinstance(wrapped_dek, str):
            raise KeyProviderError("Wrapped DEK must be a string.")

        parts = wrapped_dek.split(":", 3)
        if len(parts) != 4 or f"{parts[0]}:{parts[1]}" != ENV_WRAP_PREFIX:
            raise KeyProviderError("Malformed wrapped DEK envelope.")

        envelope_key_id, token = parts[2], parts[3]
        payload = cls.decode_urlsafe_base64(token, label="payload in wrapped DEK")

        if len(payload) <= GCM_NONCE_BYTES:
            raise KeyProviderError("Wrapped DEK payload is truncated.")

        return envelope_key_id, payload
