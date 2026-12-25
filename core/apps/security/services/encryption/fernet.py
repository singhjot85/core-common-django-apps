"""
Fernet encryption backend (local/development default).

Uses ``cryptography.fernet.Fernet`` (AES-128-CBC + HMAC-SHA256).
"""

import base64

from cryptography.fernet import Fernet, InvalidToken

from core.apps.security.constants import EncryptionAlgorithm
from core.apps.security.exceptions import DecryptionError
from core.apps.security.registry import encryption_algorithm_registry
from core.apps.security.services.encryption.base import BaseEncryptor
from core.utils.registry.class_registry import auto_register


@auto_register(encryption_algorithm_registry, key=EncryptionAlgorithm.FERNET)
class FernetEncryptor(BaseEncryptor):
    """
    Encrypt and decrypt bytes using Fernet authenticated tokens.

    Derives the URL-safe base64 Fernet key directly from the 32-byte raw DEK.
    Fernet does not natively accept AAD; use ``AESGCMEncryptor`` or
    ``AESCBCEncryptor`` when cryptographic AAD binding is required.

    Attributes:
        algorithm (str): Always ``EncryptionAlgorithm.FERNET``.
    """

    algorithm = EncryptionAlgorithm.FERNET

    def encrypt(self, data: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Encrypt bytes into a Fernet token.

        Args:
            data (bytes): Plaintext bytes to encrypt.
            raw_dek (bytes): Raw 32-byte Data Encryption Key.
            aad (bytes): Accepted for interface parity; unused by Fernet.

        Returns:
            bytes: Fernet token bytes containing version, timestamp, IV,
                ciphertext, and HMAC-SHA256.
        """
        del aad
        fernet_key = base64.urlsafe_b64encode(raw_dek)
        return Fernet(fernet_key).encrypt(data)

    def decrypt(self, payload: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Verify HMAC and decrypt a Fernet token.

        Args:
            payload (bytes): Fernet token bytes produced by ``encrypt``.
            raw_dek (bytes): Raw 32-byte Data Encryption Key.
            aad (bytes): Accepted for interface parity; unused by Fernet.

        Returns:
            bytes: Recovered plaintext bytes.

        Raises:
            DecryptionError: When the token signature fails or key is wrong.
        """
        del aad
        fernet_key = base64.urlsafe_b64encode(raw_dek)
        try:
            return Fernet(fernet_key).decrypt(payload)
        except InvalidToken as exc:
            raise DecryptionError(
                "Fernet decryption failed: invalid key or data."
            ) from exc
