"""
Multi-algorithm envelope encryption service for the core security framework.

Supports ``fernet`` (local/dev default), ``aes-256-gcm`` (AEAD with AAD), and
``aes-256-cbc`` (Encrypt-then-MAC with PKCS7 padding and HMAC-SHA256 over IV,
ciphertext, and AAD). All failures fail closed.
"""

import base64
import binascii
import hashlib
import hmac
import json
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.apps.security.constants import (
    ENVELOPE_PREFIX,
    ENVELOPE_VERSION,
    EncryptionAlgorithm,
)
from core.apps.security.exceptions import (
    DecryptionError,
    EncryptionError,
    UnsupportedAlgorithmError,
)

_DEK_BYTES = 32
_GCM_NONCE_BYTES = 12
_CBC_IV_BYTES = 16
_HMAC_BYTES = 32
_CBC_BLOCK_BITS = 128


@dataclass(frozen=True)
class ParsedEnvelope:
    """
    Structured representation of a versioned encrypted envelope string.
    """

    version: str
    algorithm: str
    key_id: str
    token: str


class EncryptionService:
    """
    Encrypt and decrypt UTF-8 strings using versioned algorithm-tagged envelopes.

    Envelope format: ``enc:v1:<algorithm>:<key_id>:<urlsafe_b64_payload>``.
    """

    @staticmethod
    def is_encrypted(value: object) -> bool:
        """
        Return True when ``value`` is a string beginning with the envelope prefix.
        """
        return isinstance(value, str) and value.startswith(f"{ENVELOPE_PREFIX}:")

    @staticmethod
    def build_aad(
        *,
        schema: str,
        model: str,
        field: str,
        json_path: str | None = None,
    ) -> bytes:
        """
        Build canonical AAD bytes binding ciphertext to schema, model, field, and path.
        """
        payload: dict[str, str] = {
            "schema": schema,
            "model": model,
            "field": field,
        }
        if json_path is not None:
            payload["json_path"] = json_path
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()

    @classmethod
    def parse_envelope(cls, value: str) -> ParsedEnvelope:
        """
        Parse and validate a versioned envelope string without decrypting it.
        """
        if not isinstance(value, str):
            raise DecryptionError("Encrypted envelope must be a string.")
        parts = value.split(":", 4)
        if len(parts) != 5 or parts[0] != "enc" or parts[1] != ENVELOPE_VERSION:
            raise DecryptionError("Malformed encryption envelope header.")
        algorithm, key_id, token = parts[2], parts[3], parts[4]
        _check_algorithm(algorithm)
        if not key_id or not token:
            raise DecryptionError("Envelope key_id and payload must not be empty.")
        return ParsedEnvelope(
            version=parts[1],
            algorithm=algorithm,
            key_id=key_id,
            token=token,
        )

    @classmethod
    def encrypt(
        cls,
        plaintext: str,
        *,
        raw_dek: bytes,
        key_id: str,
        algorithm: str = EncryptionAlgorithm.FERNET,
        aad: bytes | None = None,
    ) -> str:
        """
        Encrypt ``plaintext`` into a versioned envelope using the specified algorithm.
        """
        _check_dek(raw_dek)
        _check_algorithm(algorithm)
        if not key_id or ":" in key_id:
            raise EncryptionError("Encryption requires a non-empty key_id without ':'.")
        data = plaintext.encode("utf-8")
        aad_bytes = aad or b""
        payload = _ENCRYPTORS[algorithm](data, raw_dek, aad_bytes)
        token = base64.urlsafe_b64encode(payload).decode("ascii")
        return f"{ENVELOPE_PREFIX}:{algorithm}:{key_id}:{token}"

    @classmethod
    def decrypt(
        cls,
        envelope: str,
        *,
        raw_dek: bytes,
        expected_key_id: str | None = None,
        expected_algorithm: str | None = None,
        aad: bytes | None = None,
    ) -> str:
        """
        Verify and decrypt a versioned envelope, failing closed on any mismatch.
        """
        _check_dek(raw_dek)
        parsed = cls.parse_envelope(envelope)
        _check_envelope_bindings(parsed, expected_key_id, expected_algorithm)
        payload = _decode_token(parsed.token)
        aad_bytes = aad or b""
        plaintext_bytes = _DECRYPTORS[parsed.algorithm](payload, raw_dek, aad_bytes)
        try:
            return plaintext_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DecryptionError("Decrypted payload is not valid UTF-8.") from exc


def _check_dek(raw_dek: bytes) -> None:
    """
    Require raw DEK material to be exactly 32 bytes.
    """
    if not isinstance(raw_dek, bytes) or len(raw_dek) != _DEK_BYTES:
        raise EncryptionError(f"DEK material must be exactly {_DEK_BYTES} bytes.")


def _check_algorithm(algorithm: str) -> None:
    """
    Reject unsupported encryption algorithm identifiers.
    """
    if algorithm not in _ENCRYPTORS:
        raise UnsupportedAlgorithmError(
            f"Unsupported encryption algorithm: '{algorithm}'."
        )


def _check_envelope_bindings(
    parsed: ParsedEnvelope,
    expected_key_id: str | None,
    expected_algorithm: str | None,
) -> None:
    """
    Verify envelope metadata matches the key record selected for decryption.
    """
    if expected_key_id is not None and parsed.key_id != expected_key_id:
        raise DecryptionError(
            f"Envelope key_id '{parsed.key_id}' does not match '{expected_key_id}'."
        )
    if expected_algorithm is not None and parsed.algorithm != expected_algorithm:
        raise DecryptionError(
            f"Envelope algorithm '{parsed.algorithm}' does not match "
            f"'{expected_algorithm}'."
        )


def _decode_token(token: str) -> bytes:
    """
    Decode a urlsafe-base64 envelope payload strictly.
    """
    try:
        return base64.b64decode(token.encode("ascii"), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error) as exc:
        raise DecryptionError("Malformed base64 ciphertext payload.") from exc


def _encrypt_fernet(data: bytes, raw_dek: bytes, _aad: bytes) -> bytes:
    """
    Encrypt bytes using Fernet (AES-128-CBC + HMAC-SHA256).
    """
    fernet_key = base64.urlsafe_b64encode(raw_dek)
    return Fernet(fernet_key).encrypt(data)


def _decrypt_fernet(payload: bytes, raw_dek: bytes, _aad: bytes) -> bytes:
    """
    Decrypt bytes using Fernet, raising ``DecryptionError`` on invalid tokens.
    """
    fernet_key = base64.urlsafe_b64encode(raw_dek)
    try:
        return Fernet(fernet_key).decrypt(payload)
    except InvalidToken as exc:
        raise DecryptionError("Fernet decryption failed: invalid key or data.") from exc


def _encrypt_aes_gcm(data: bytes, raw_dek: bytes, aad: bytes) -> bytes:
    """
    Encrypt bytes using AES-256-GCM with a random 96-bit nonce and AAD.
    """
    nonce = os.urandom(_GCM_NONCE_BYTES)
    ciphertext = AESGCM(raw_dek).encrypt(nonce, data, aad or None)
    return nonce + ciphertext


def _decrypt_aes_gcm(payload: bytes, raw_dek: bytes, aad: bytes) -> bytes:
    """
    Decrypt bytes using AES-256-GCM and verify the authentication tag.
    """
    if len(payload) <= _GCM_NONCE_BYTES:
        raise DecryptionError("AES-256-GCM payload is truncated.")
    nonce = payload[:_GCM_NONCE_BYTES]
    ciphertext = payload[_GCM_NONCE_BYTES:]
    try:
        return AESGCM(raw_dek).decrypt(nonce, ciphertext, aad or None)
    except InvalidTag as exc:
        raise DecryptionError(
            "AES-256-GCM decryption failed: invalid key, AAD, or tag."
        ) from exc


def _derive_cbc_subkeys(raw_dek: bytes) -> tuple[bytes, bytes]:
    """
    Derive independent 256-bit encryption and HMAC subkeys from a DEK.
    """
    enc_key = hashlib.sha256(b"enc:" + raw_dek).digest()
    mac_key = hashlib.sha256(b"mac:" + raw_dek).digest()
    return enc_key, mac_key


def _compute_cbc_mac(mac_key: bytes, iv: bytes, ciphertext: bytes, aad: bytes) -> bytes:
    """
    Compute HMAC-SHA256 over IV, ciphertext, and length-prefixed AAD (Encrypt-then-MAC).
    """
    mac = hmac.new(mac_key, digestmod=hashlib.sha256)
    mac.update(iv)
    mac.update(ciphertext)
    mac.update(len(aad).to_bytes(4, "big"))
    mac.update(aad)
    return mac.digest()


def _encrypt_aes_cbc_etm(data: bytes, raw_dek: bytes, aad: bytes) -> bytes:
    """
    Encrypt bytes using AES-256-CBC with PKCS7 padding and HMAC-SHA256 EtM.
    """
    enc_key, mac_key = _derive_cbc_subkeys(raw_dek)
    padder = padding.PKCS7(_CBC_BLOCK_BITS).padder()
    padded = padder.update(data) + padder.finalize()
    iv = os.urandom(_CBC_IV_BYTES)
    encryptor = Cipher(algorithms.AES(enc_key), modes.CBC(iv)).encryptor()
    ciphertext = encryptor.update(padded) + encryptor.finalize()
    tag = _compute_cbc_mac(mac_key, iv, ciphertext, aad)
    return iv + tag + ciphertext


def _decrypt_aes_cbc_etm(payload: bytes, raw_dek: bytes, aad: bytes) -> bytes:
    """
    Verify HMAC-SHA256 in constant time, then decrypt and unpad AES-256-CBC.
    """
    min_len = _CBC_IV_BYTES + _HMAC_BYTES
    if len(payload) <= min_len:
        raise DecryptionError("AES-256-CBC payload is truncated.")
    iv = payload[:_CBC_IV_BYTES]
    tag = payload[_CBC_IV_BYTES:min_len]
    ciphertext = payload[min_len:]
    enc_key, mac_key = _derive_cbc_subkeys(raw_dek)
    expected_tag = _compute_cbc_mac(mac_key, iv, ciphertext, aad)
    if not hmac.compare_digest(tag, expected_tag):
        raise DecryptionError(
            "AES-256-CBC authentication failed: invalid key, AAD, or MAC."
        )
    decryptor = Cipher(algorithms.AES(enc_key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = padding.PKCS7(_CBC_BLOCK_BITS).unpadder()
    try:
        return unpadder.update(padded) + unpadder.finalize()
    except ValueError as exc:
        raise DecryptionError("AES-256-CBC unpadding failed.") from exc


_ENCRYPTORS = {
    EncryptionAlgorithm.FERNET: _encrypt_fernet,
    EncryptionAlgorithm.AES_256_GCM: _encrypt_aes_gcm,
    EncryptionAlgorithm.AES_256_CBC: _encrypt_aes_cbc_etm,
}

_DECRYPTORS = {
    EncryptionAlgorithm.FERNET: _decrypt_fernet,
    EncryptionAlgorithm.AES_256_GCM: _decrypt_aes_gcm,
    EncryptionAlgorithm.AES_256_CBC: _decrypt_aes_cbc_etm,
}
