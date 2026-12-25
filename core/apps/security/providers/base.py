"""
Abstract base contract for Key Encryption Key (KEK) providers.
"""

from abc import ABC, abstractmethod


class BaseKeyProvider(ABC):
    """
    Wrap and unwrap per-schema Data Encryption Keys using an external or local KEK.
    """

    provider_type: str

    @abstractmethod
    def wrap_key(self, raw_dek: bytes, provider_key_id: str) -> str:
        """
        Encrypt and encode ``raw_dek`` using the KEK identified by ``provider_key_id``.
        """

    @abstractmethod
    def unwrap_key(self, wrapped_dek: str, provider_key_id: str) -> bytes:
        """
        Decode and decrypt ``wrapped_dek`` using the KEK identified by ``provider_key_id``.
        """
