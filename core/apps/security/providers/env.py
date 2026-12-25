"""
Environment/settings-backed KEK provider using AES-256-GCM key wrapping.
"""

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.apps.security import app_settings
from core.apps.security.constants import KeyProviderType
from core.apps.security.exceptions import KeyProviderError
from core.apps.security.providers.base import BaseKeyProvider

_WRAP_PREFIX = "env:v1"
_NONCE_BYTES = 12
_KEK_BYTES = 32
_DEK_BYTES = 32


class EnvironmentKeyProvider(BaseKeyProvider):
    """
    Wrap and unwrap DEKs with versioned base64-encoded 256-bit KEKs from settings.

    Every missing, empty, or malformed KEK or wrapped payload fails closed.
    """

    provider_type = KeyProviderType.ENV

    def wrap_key(self, raw_dek: bytes, provider_key_id: str) -> str:
        """
        Wrap a 32-byte DEK using the configured AES-256-GCM KEK.
        """
        _check_dek_bytes(raw_dek)
        kek = _resolve_kek(provider_key_id)
        nonce = os.urandom(_NONCE_BYTES)
        aad = _build_wrap_aad(provider_key_id)
        ciphertext = AESGCM(kek).encrypt(nonce, raw_dek, aad)
        token = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{_WRAP_PREFIX}:{provider_key_id}:{token}"

    def unwrap_key(self, wrapped_dek: str, provider_key_id: str) -> bytes:
        """
        Unwrap a wrapped DEK envelope and verify its KEK identifier and GCM tag.
        """
        envelope_key_id, payload = _parse_wrapped_envelope(wrapped_dek)
        if envelope_key_id != provider_key_id:
            raise KeyProviderError(
                f"Wrapped DEK key id '{envelope_key_id}' does not match "
                f"expected '{provider_key_id}'."
            )
        kek = _resolve_kek(provider_key_id)
        nonce = payload[:_NONCE_BYTES]
        ciphertext = payload[_NONCE_BYTES:]
        aad = _build_wrap_aad(provider_key_id)
        try:
            raw_dek = AESGCM(kek).decrypt(nonce, ciphertext, aad)
        except InvalidTag as exc:
            raise KeyProviderError("Failed to unwrap DEK: invalid KEK or tag.") from exc
        _check_dek_bytes(raw_dek)
        return raw_dek


def _build_wrap_aad(provider_key_id: str) -> bytes:
    """
    Return domain-separated AAD binding a wrapped DEK to its KEK identifier.
    """
    return f"{_WRAP_PREFIX}:{provider_key_id}".encode()


def _check_dek_bytes(raw_dek: bytes) -> None:
    """
    Require raw DEK material to be exactly 32 bytes.
    """
    if not isinstance(raw_dek, bytes) or len(raw_dek) != _DEK_BYTES:
        raise KeyProviderError(f"DEK material must be exactly {_DEK_BYTES} bytes.")


def _resolve_kek(provider_key_id: str) -> bytes:
    """
    Look up and strictly validate a base64-encoded 32-byte KEK from settings.
    """
    if not provider_key_id:
        raise KeyProviderError("ACTIVE_KEK_ID / provider_key_id must not be empty.")
    env_keks = app_settings.ENV_KEKS
    if not isinstance(env_keks, dict):
        raise KeyProviderError("CORE_SECURITY_SETTINGS['ENV_KEKS'] must be a mapping.")
    encoded = env_keks.get(provider_key_id)
    if not isinstance(encoded, str) or not encoded.strip():
        raise KeyProviderError(f"Missing KEK for provider_key_id '{provider_key_id}'.")
    return _decode_kek(encoded, provider_key_id)


def _decode_kek(encoded: str, provider_key_id: str) -> bytes:
    """
    Decode a strict base64 KEK string and enforce a 256-bit key length.
    """
    try:
        kek = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (ValueError, binascii.Error) as exc:
        raise KeyProviderError(
            f"Malformed base64 KEK for provider_key_id '{provider_key_id}'."
        ) from exc
    if len(kek) != _KEK_BYTES:
        raise KeyProviderError(
            f"KEK '{provider_key_id}' must decode to exactly {_KEK_BYTES} bytes."
        )
    return kek


def _parse_wrapped_envelope(wrapped_dek: str) -> tuple[str, bytes]:
    """
    Parse ``env:v1:<provider_key_id>:<b64_payload>`` into key id and raw bytes.
    """
    if not isinstance(wrapped_dek, str):
        raise KeyProviderError("Wrapped DEK must be a string.")
    parts = wrapped_dek.split(":", 3)
    if len(parts) != 4 or f"{parts[0]}:{parts[1]}" != _WRAP_PREFIX:
        raise KeyProviderError("Malformed wrapped DEK envelope.")
    envelope_key_id, token = parts[2], parts[3]
    try:
        payload = base64.urlsafe_b64decode(token.encode("ascii"))
    except (ValueError, binascii.Error) as exc:
        raise KeyProviderError("Malformed base64 payload in wrapped DEK.") from exc
    if len(payload) <= _NONCE_BYTES:
        raise KeyProviderError("Wrapped DEK payload is truncated.")
    return envelope_key_id, payload
