"""
Key provider registry and factory helpers.
"""

from core.apps.security import app_settings
from core.apps.security.constants import KeyProviderType
from core.apps.security.exceptions import KeyProviderError
from core.apps.security.providers.base import BaseKeyProvider
from core.apps.security.providers.env import EnvironmentKeyProvider

_PROVIDER_REGISTRY: dict[str, type[BaseKeyProvider]] = {
    KeyProviderType.ENV: EnvironmentKeyProvider,
}


def get_key_provider(provider_type: str | None = None) -> BaseKeyProvider:
    """
    Instantiate the requested key provider, defaulting to ``app_settings.KEY_PROVIDER``.
    """
    resolved = provider_type or app_settings.KEY_PROVIDER
    provider_cls = _PROVIDER_REGISTRY.get(resolved)
    if provider_cls is None:
        raise KeyProviderError(f"Unsupported key provider: '{resolved}'.")
    return provider_cls()


__all__ = [
    "BaseKeyProvider",
    "EnvironmentKeyProvider",
    "get_key_provider",
]
