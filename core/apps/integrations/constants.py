"""
Dynamic choices for integrations and credentials management.

Uses ``LazyDynamicChoices`` so each app contributes its own provider
capability keys and credential provider names in ``AppConfig.ready()``
without modifying core enums.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _

from core.libraries.swappable_settings import LazyDynamicChoices


class DefaultIntegrationKeyChoices(models.TextChoices):
    """
    Minimal built-in placeholder contributed to ``IntegrationKeyChoices``.
    """

    TEST = "test", _("Test")


class DefaultCredentialsNameChoices(models.TextChoices):
    """
    Minimal built-in placeholder contributed to ``CredentialsNameChoices``.
    """

    TEST = "test", _("Test")


IntegrationKeyChoices = LazyDynamicChoices()
CredentialsNameChoices = LazyDynamicChoices()

# Seed defaults eagerly so class-level field declarations and migrations see them
# immediately, while still allowing apps to contribute more on AppConfig.ready().
IntegrationKeyChoices.contribute(DefaultIntegrationKeyChoices)
CredentialsNameChoices.contribute(DefaultCredentialsNameChoices)


def get_integration_key_choices() -> list[tuple]:
    """
    Return runtime integration key choices from ``IntegrationKeyChoices``.
    """
    return IntegrationKeyChoices.choices


def get_credentials_name_choices() -> list[tuple]:
    """
    Return runtime credential provider name choices from ``CredentialsNameChoices``.
    """
    return CredentialsNameChoices.choices
