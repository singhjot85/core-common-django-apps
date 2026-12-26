"""
Abstract base class and envelope dataclass for symmetric encryption backends.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class ParsedEnvelope:
    """
    Structured representation of a parsed versioned encryption envelope.

    Attributes:
        version (str): Envelope schema version (currently ``v1``).
        algorithm (str): Algorithm identifier registered in
            ``encryption_algorithm_registry``.
        key_id (str): UUID string of the ``SecurityKey`` that encrypted this value.
        token (str): URL-safe base64 ciphertext payload.
    """

    version: str
    algorithm: str
    key_id: str
    token: str


class BaseEncryptor(ABC):
    """
    Low-level authenticated symmetric encryption backend for raw byte payloads.

    Concrete subclasses live in their own module under
    ``core.apps.security.services.encryption`` and register in
    ``core.apps.security.registry.encryption_algorithm_registry``.

    Attributes:
        algorithm (str): Registry key matching ``EncryptionAlgorithm`` value.
    """

    algorithm: str

    @abstractmethod
    def encrypt(self, data: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Encrypt plaintext bytes under ``raw_dek`` with optional AAD.

        Args:
            data (bytes): UTF-8 encoded plaintext bytes.
            raw_dek (bytes): Raw 32-byte Data Encryption Key.
            aad (bytes): Associated authenticated data (empty bytes when unused).

        Returns:
            bytes: Authenticated ciphertext payload (including nonce/IV/tag).
        """

    @abstractmethod
    def decrypt(self, payload: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Verify and decrypt an authenticated ciphertext payload.

        Args:
            payload (bytes): Raw payload produced by ``encrypt``.
            raw_dek (bytes): Raw 32-byte Data Encryption Key.
            aad (bytes): Associated authenticated data matching encryption time.

        Returns:
            bytes: Recovered plaintext bytes.

        Raises:
            DecryptionError: When the payload is truncated, tampered, or
                decrypted with the wrong key or AAD.
        """
