"""
Create provider configuration and credential model instances.
"""

import factory

from core.apps.integrations import (
    get_credentials_manager_model,
    get_integration_model,
)
from core.apps.integrations.constants import (
    DefaultCredentialsNameChoices,
    DefaultIntegrationKeyChoices,
)
from core.apps.security.services.key_manager import KeyManager

Integration = get_integration_model()
CredentialsManager = get_credentials_manager_model()


class CredentialsManagerFactory(factory.django.DjangoModelFactory):
    """
    Factory for generating encrypted provider credentials instances.
    """

    class Meta:
        model = CredentialsManager

    name = DefaultCredentialsNameChoices.TEST
    details = factory.LazyFunction(dict)
    security_key = factory.LazyFunction(lambda: KeyManager().provision_primary_key())


class IntegrationFactory(factory.django.DjangoModelFactory):
    """
    Factory for generating Integration service configuration instances.
    """

    class Meta:
        model = Integration

    integration_key = DefaultIntegrationKeyChoices.TEST
    label = factory.Sequence(lambda n: f"Integration {n}")
    is_active = True
    mock = True


__all__ = [
    "CredentialsManagerFactory",
    "IntegrationFactory",
]
