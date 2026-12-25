"""
AES-256-GCM encryption backend (optional AEAD opt-in).

Provides authenticated encryption with a fresh 96-bit random nonce and native
Associated Authenticated Data (AAD) binding.
"""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.apps.security.constants import GCM_NONCE_BYTES, EncryptionAlgorithm
from core.apps.security.exceptions import DecryptionError
from core.apps.security.registry import encryption_algorithm_registry
from core.apps.security.services.encryption.base import BaseEncryptor
from core.utils.registry.class_registry import auto_register


@auto_register(encryption_algorithm_registry, key=EncryptionAlgorithm.AES_256_GCM)
class AESGCMEncryptor(BaseEncryptor):
    """
    Encrypt and decrypt bytes using AES-256-GCM.

    Payload layout: ``<12-byte nonce><ciphertext + 16-byte GCM tag>``.

    Attributes:
        algorithm (str): Always ``EncryptionAlgorithm.AES_256_GCM``.
    """

    algorithm = EncryptionAlgorithm.AES_256_GCM

    def encrypt(self, data: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Encrypt bytes using AES-256-GCM with a fresh random 96-bit nonce.

        Args:
            data (bytes): Plaintext bytes to encrypt.
            raw_dek (bytes): Raw 32-byte AES-256 key.
            aad (bytes): Optional associated data authenticated alongside ciphertext.

        Returns:
            bytes: Concatenation of ``nonce`` and ``ciphertext + tag``.
        """
        nonce = os.urandom(GCM_NONCE_BYTES)
        ciphertext = AESGCM(raw_dek).encrypt(nonce, data, aad or None)
        return nonce + ciphertext

    def decrypt(self, payload: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Verify the GCM authentication tag and decrypt the ciphertext payload.

        Args:
            payload (bytes): Bytes formatted as ``nonce + ciphertext + tag``.
            raw_dek (bytes): Raw 32-byte AES-256 key.
            aad (bytes): Associated data matching the value used at encryption time.

        Returns:
            bytes: Recovered plaintext bytes.

        Raises:
            DecryptionError: When the payload is truncated or authentication fails.
        """
        if len(payload) <= GCM_NONCE_BYTES:
            raise DecryptionError("AES-256-GCM payload is truncated.")

        nonce = payload[:GCM_NONCE_BYTES]
        ciphertext = payload[GCM_NONCE_BYTES:]

        try:
            return AESGCM(raw_dek).decrypt(nonce, ciphertext, aad or None)
        except InvalidTag as exc:
            raise DecryptionError(
                "AES-256-GCM decryption failed: invalid key, AAD, or tag."
            ) from exc
