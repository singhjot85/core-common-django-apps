"""
Lookup helpers for registered key providers and encryption algorithms.
"""

import typing

from core.apps.security import app_settings
from core.apps.security.exceptions import (
    KeyProviderError,
    UnsupportedAlgorithmError,
)
from core.apps.security.providers import EnvironmentKeyProvider  # noqa: F401
from core.apps.security.registry import (
    encryption_algorithm_registry,
    key_provider_registry,
)

if typing.TYPE_CHECKING:
    from core.apps.security.providers.base import BaseKeyProvider
    from core.apps.security.services.encryption.base import BaseEncryptor


def get_key_provider(provider_type: str | None = None) -> "BaseKeyProvider":
    """
    Instantiate the requested KEK provider from ``key_provider_registry``.

    Defaults to ``app_settings.KEY_PROVIDER`` when ``provider_type`` is omitted.
    Fails closed if the provider type (for example ``AWS_KMS`` before an adapter
    is registered) is not present in the registry.

    Args:
        provider_type (str, optional): Provider key from ``KeyProviderType``.
            Defaults to ``app_settings.KEY_PROVIDER``.

    Returns:
        BaseKeyProvider: Newly instantiated key provider backend.

    Raises:
        KeyProviderError: When ``provider_type`` is not registered.
    """
    resolved = provider_type or app_settings.KEY_PROVIDER
    provider_cls = key_provider_registry.get(resolved)
    if provider_cls is None:
        raise KeyProviderError(f"Unsupported key provider: '{resolved}'.")
    return provider_cls()


def get_encryptor(algorithm: str) -> "BaseEncryptor":
    """
    Instantiate the requested encryption backend from ``encryption_algorithm_registry``.

    Args:
        algorithm (str): Algorithm identifier from ``EncryptionAlgorithm``
            (``fernet``, ``aes-256-gcm``, or ``aes-256-cbc``).

    Returns:
        BaseEncryptor: Newly instantiated symmetric encryption backend.

    Raises:
        UnsupportedAlgorithmError: When ``algorithm`` is not registered.
    """
    encryptor_cls = encryption_algorithm_registry.get(algorithm)
    if encryptor_cls is None:
        raise UnsupportedAlgorithmError(
            f"Unsupported encryption algorithm: '{algorithm}'."
        )
    return encryptor_cls()


__all__ = [
    "get_encryptor",
    "get_key_provider",
]
