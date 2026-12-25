"""
Multi-algorithm envelope encryption service and backend exports.

Dispatches symmetric encryption operations to the backend registered in
``core.apps.security.registry.encryption_algorithm_registry`` via
``core.apps.security.utils.get_encryptor``.
"""

import base64
import binascii
import json

from core.apps.security.constants import (
    DEK_BYTES,
    ENVELOPE_PREFIX,
    ENVELOPE_VERSION,
    EncryptionAlgorithm,
)
from core.apps.security.exceptions import (
    DecryptionError,
    EncryptionError,
)
from core.apps.security.services.encryption.aes_cbc import AESCBCEncryptor
from core.apps.security.services.encryption.aes_gcm import AESGCMEncryptor
from core.apps.security.services.encryption.base import BaseEncryptor, ParsedEnvelope
from core.apps.security.services.encryption.fernet import FernetEncryptor
from core.apps.security.utils import get_encryptor


class EncryptionService:
    """
    Encrypt and decrypt UTF-8 strings using versioned algorithm-tagged envelopes.

    Envelope format:
        ``enc:v1:<algorithm>:<key_id>:<urlsafe_b64_payload>``

    All failures fail closed by raising ``EncryptionError``, ``DecryptionError``,
    or ``UnsupportedAlgorithmError``.
    """

    @staticmethod
    def is_encrypted(value: object) -> bool:
        """
        Return True when ``value`` is a string beginning with the envelope prefix.

        Args:
            value (object): Candidate value read from a model field or input.

        Returns:
            bool: True when ``value`` starts with ``enc:v1:``.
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

        Args:
            schema (str): Active PostgreSQL schema name.
            model (str): Django model label (for example ``integrations.CredentialsManager``).
            field (str): Concrete field name owning the ciphertext.
            json_path (str, optional): Nested JSON path for key-by-key encryption.

        Returns:
            bytes: Deterministic UTF-8 JSON bytes sorted by key with no extra spaces.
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

        Args:
            value (str): Envelope string formatted as ``enc:v1:<alg>:<key_id>:<token>``.

        Returns:
            ParsedEnvelope: Parsed header fields and base64 payload token.

        Raises:
            DecryptionError: When the value is not a string, header is malformed,
                or ``key_id`` / ``token`` is empty.
            UnsupportedAlgorithmError: When the envelope references an unregistered algorithm.
        """
        if not isinstance(value, str):
            raise DecryptionError("Encrypted envelope must be a string.")

        parts = value.split(":", 4)
        if len(parts) != 5 or parts[0] != "enc" or parts[1] != ENVELOPE_VERSION:
            raise DecryptionError("Malformed encryption envelope header.")

        algorithm, key_id, token = parts[2], parts[3], parts[4]
        get_encryptor(algorithm)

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

        Args:
            plaintext (str): UTF-8 string to encrypt.
            raw_dek (bytes): Raw 32-byte Data Encryption Key.
            key_id (str): ``SecurityKey`` UUID string (must not contain ``:``).
            algorithm (str, optional): Registered algorithm identifier.
                Defaults to ``EncryptionAlgorithm.FERNET``.
            aad (bytes, optional): Associated authenticated data for AEAD/EtM backends.

        Returns:
            str: Versioned envelope string ready for database persistence.

        Raises:
            EncryptionError: When ``raw_dek`` is not 32 bytes or ``key_id`` is invalid.
            UnsupportedAlgorithmError: When ``algorithm`` is not registered.
        """
        cls._check_dek(raw_dek)
        encryptor = get_encryptor(algorithm)

        if not key_id or ":" in key_id:
            raise EncryptionError("Encryption requires a non-empty key_id without ':'.")

        data = plaintext.encode("utf-8")
        payload = encryptor.encrypt(data, raw_dek, aad or b"")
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

        Args:
            envelope (str): Versioned ciphertext envelope from storage.
            raw_dek (bytes): Raw 32-byte Data Encryption Key.
            expected_key_id (str, optional): Key UUID expected in the envelope header.
            expected_algorithm (str, optional): Algorithm expected in the envelope header.
            aad (bytes, optional): Associated authenticated data matching encryption time.

        Returns:
            str: Decrypted UTF-8 plaintext string.

        Raises:
            EncryptionError: When ``raw_dek`` is not 32 bytes.
            DecryptionError: When header, bindings, base64 payload, authentication
                tag/MAC, or UTF-8 decoding fails.
            UnsupportedAlgorithmError: When the envelope algorithm is not registered.
        """
        cls._check_dek(raw_dek)
        parsed = cls.parse_envelope(envelope)
        cls._check_envelope_bindings(parsed, expected_key_id, expected_algorithm)

        payload = cls._decode_token(parsed.token)
        encryptor = get_encryptor(parsed.algorithm)
        plaintext_bytes = encryptor.decrypt(payload, raw_dek, aad or b"")

        try:
            return plaintext_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DecryptionError("Decrypted payload is not valid UTF-8.") from exc

    @staticmethod
    def _check_dek(raw_dek: bytes) -> None:
        """
        Require raw DEK material to be exactly ``DEK_BYTES`` bytes.
        """
        if not isinstance(raw_dek, bytes) or len(raw_dek) != DEK_BYTES:
            raise EncryptionError(f"DEK material must be exactly {DEK_BYTES} bytes.")

    @staticmethod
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

    @staticmethod
    def _decode_token(token: str) -> bytes:
        """
        Decode a URL-safe base64 envelope payload strictly.
        """
        try:
            return base64.b64decode(
                token.encode("ascii"),
                altchars=b"-_",
                validate=True,
            )
        except (ValueError, binascii.Error) as exc:
            raise DecryptionError("Malformed base64 ciphertext payload.") from exc


__all__ = [
    "AESCBCEncryptor",
    "AESGCMEncryptor",
    "BaseEncryptor",
    "EncryptionService",
    "FernetEncryptor",
    "ParsedEnvelope",
]
