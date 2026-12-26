"""
AES-256-CBC Encrypt-then-MAC backend (optional authenticated opt-in).

Combines AES-256-CBC with PKCS7 padding and HMAC-SHA256 over the IV,
ciphertext, and length-prefixed AAD so tampering and padding-oracle attacks
are rejected in constant time before decryption.
"""

import hashlib
import hmac
import os

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from core.apps.security.constants import (
    AAD_LENGTH_PREFIX_BYTES,
    CBC_BLOCK_BITS,
    CBC_IV_BYTES,
    HMAC_BYTES,
    EncryptionAlgorithm,
)
from core.apps.security.exceptions import DecryptionError
from core.apps.security.registry import encryption_algorithm_registry
from core.apps.security.services.encryption.base import BaseEncryptor
from core.utils.registry.class_registry import auto_register


@auto_register(encryption_algorithm_registry, key=EncryptionAlgorithm.AES_256_CBC)
class AESCBCEncryptor(BaseEncryptor):
    """
    Encrypt and decrypt bytes using AES-256-CBC with PKCS7 and HMAC-SHA256 EtM.

    Derives separate 256-bit encryption and MAC subkeys from the raw DEK via
    domain-separated SHA-256 so the same key bytes are never reused for both
    primitives.

    Payload layout: ``<16-byte IV><32-byte HMAC-SHA256><ciphertext>``.

    Attributes:
        algorithm (str): Always ``EncryptionAlgorithm.AES_256_CBC``.
    """

    algorithm = EncryptionAlgorithm.AES_256_CBC

    def encrypt(self, data: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Encrypt bytes using AES-256-CBC and append an HMAC-SHA256 tag (EtM).

        Args:
            data (bytes): Plaintext bytes to encrypt.
            raw_dek (bytes): Raw 32-byte DEK used to derive enc and MAC subkeys.
            aad (bytes): Optional associated data bound into the HMAC tag.

        Returns:
            bytes: Concatenation of ``iv + mac_tag + ciphertext``.
        """
        enc_key, mac_key = self._derive_subkeys(raw_dek)

        padder = padding.PKCS7(CBC_BLOCK_BITS).padder()
        padded = padder.update(data) + padder.finalize()

        iv = os.urandom(CBC_IV_BYTES)
        encryptor = Cipher(algorithms.AES(enc_key), modes.CBC(iv)).encryptor()
        ciphertext = encryptor.update(padded) + encryptor.finalize()

        tag = self._compute_mac(mac_key, iv, ciphertext, aad)
        return iv + tag + ciphertext

    def decrypt(self, payload: bytes, raw_dek: bytes, aad: bytes) -> bytes:
        """
        Verify HMAC-SHA256 in constant time, then decrypt and unpad AES-256-CBC.

        Args:
            payload (bytes): Bytes formatted as ``iv + mac_tag + ciphertext``.
            raw_dek (bytes): Raw 32-byte DEK matching encryption time.
            aad (bytes): Associated data matching encryption time.

        Returns:
            bytes: Recovered plaintext bytes.

        Raises:
            DecryptionError: When the payload is truncated, MAC verification
                fails, or PKCS7 unpadding fails.
        """
        min_len = CBC_IV_BYTES + HMAC_BYTES
        if len(payload) <= min_len:
            raise DecryptionError("AES-256-CBC payload is truncated.")

        iv = payload[:CBC_IV_BYTES]
        tag = payload[CBC_IV_BYTES:min_len]
        ciphertext = payload[min_len:]

        enc_key, mac_key = self._derive_subkeys(raw_dek)
        expected_tag = self._compute_mac(mac_key, iv, ciphertext, aad)

        if not hmac.compare_digest(tag, expected_tag):
            raise DecryptionError(
                "AES-256-CBC authentication failed: invalid key, AAD, or MAC."
            )

        decryptor = Cipher(algorithms.AES(enc_key), modes.CBC(iv)).decryptor()
        padded = decryptor.update(ciphertext) + decryptor.finalize()

        unpadder = padding.PKCS7(CBC_BLOCK_BITS).unpadder()
        try:
            return unpadder.update(padded) + unpadder.finalize()
        except ValueError as exc:
            raise DecryptionError("AES-256-CBC unpadding failed.") from exc

    @staticmethod
    def _derive_subkeys(raw_dek: bytes) -> tuple[bytes, bytes]:
        """
        Derive independent 256-bit encryption and HMAC subkeys from a DEK.
        """
        enc_key = hashlib.sha256(b"enc:" + raw_dek).digest()
        mac_key = hashlib.sha256(b"mac:" + raw_dek).digest()
        return enc_key, mac_key

    @staticmethod
    def _compute_mac(mac_key: bytes, iv: bytes, ciphertext: bytes, aad: bytes) -> bytes:
        """
        Compute HMAC-SHA256 over IV, ciphertext, and length-prefixed AAD.
        """
        mac = hmac.new(mac_key, digestmod=hashlib.sha256)
        mac.update(iv)
        mac.update(ciphertext)
        mac.update(len(aad).to_bytes(AAD_LENGTH_PREFIX_BYTES, "big"))
        mac.update(aad)
        return mac.digest()
