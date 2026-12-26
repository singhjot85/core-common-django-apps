"""
Django AppConfig for the core integrations framework.
"""

from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    """
    AppConfig for the core integrations framework.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.integrations"
    label = "integrations"
    verbose_name = "Integrations"

    def ready(self) -> None:
        """
        Ensure built-in integration and credential choices are registered.
        """
        from core.apps.integrations.constants import (  # noqa: PLC0415
            CredentialsNameChoices,
            DefaultCredentialsNameChoices,
            DefaultIntegrationKeyChoices,
            IntegrationKeyChoices,
        )

        IntegrationKeyChoices.contribute(DefaultIntegrationKeyChoices)
        CredentialsNameChoices.contribute(DefaultCredentialsNameChoices)
