"""
Create provider configuration and credential model instances.
"""

import factory

from core.apps.integrations import (
    get_credentials_manager_model,
    get_integration_model,
)
from core.apps.integrations.constants import (
    CredentialsNameChoices,
    IntegrationKeyChoices,
)

Integration = get_integration_model()
CredentialsManager = get_credentials_manager_model()


class CredentialsManagerFactory(factory.django.DjangoModelFactory):
    """Factory for generating provider credentials instances."""

    class Meta:
        model = CredentialsManager

    name = CredentialsNameChoices.SENDGRID
    details = factory.LazyFunction(dict)


class IntegrationFactory(factory.django.DjangoModelFactory):
    """Factory for generating Integration service configuration instances."""

    class Meta:
        model = Integration

    integration_key = IntegrationKeyChoices.SENDGRID_EMAIL
    label = factory.Sequence(lambda n: f"Integration {n}")
    is_active = True
    mock = True


__all__ = [
    "CredentialsManagerFactory",
    "IntegrationFactory",
]
