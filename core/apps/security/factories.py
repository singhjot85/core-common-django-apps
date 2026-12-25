"""
Factories for creating SecurityKey model instances in tests.
"""

import base64
import os

import factory

from core.apps.security import app_settings, get_security_key_model
from core.apps.security.constants import (
    EncryptionAlgorithm,
    KeyProviderType,
    KeyStatus,
)
from core.apps.security.providers import get_key_provider

SecurityKey = get_security_key_model()


def _wrap_test_dek() -> str:
    """
    Generate and wrap a random 32-byte DEK using the configured key provider.
    """
    provider = get_key_provider(app_settings.KEY_PROVIDER)
    raw_dek = os.urandom(32)
    return provider.wrap_key(raw_dek, app_settings.ACTIVE_KEK_ID)


class SecurityKeyFactory(factory.django.DjangoModelFactory):
    """
    Factory for generating wrapped SecurityKey instances.
    """

    class Meta:
        model = SecurityKey

    encrypted_key = factory.LazyFunction(_wrap_test_dek)
    provider = KeyProviderType.ENV
    provider_key_id = factory.LazyFunction(
        lambda: app_settings.ACTIVE_KEK_ID or "test-v1"
    )
    version = factory.Sequence(lambda n: n + 1)
    algorithm = EncryptionAlgorithm.FERNET
    is_primary = True
    status = KeyStatus.ACTIVE


def make_test_kek() -> str:
    """
    Return a random base64-encoded 32-byte KEK suitable for test settings.
    """
    return base64.b64encode(os.urandom(32)).decode("ascii")


__all__ = [
    "SecurityKeyFactory",
    "make_test_kek",
]
