from django.apps import AppConfig


class CommunicationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.communications"
    label = "communications"
    verbose_name = "Communications"

    def ready(self):
        """Register configured delivery log models and integration choices."""
        self.register_to_service_registry()
        self.contribute_to_integration_choices()

    def contribute_to_integration_choices(self):
        """
        Register communications integration keys and credential provider names.

        Contributes ``CommunicationIntegrationKeyChoices`` and
        ``CommunicationCredentialsNameChoices`` to the lazy choice registries
        in ``core.apps.integrations.constants``.
        """
        from core.apps.communications.constants import (  # noqa: PLC0415
            CommunicationCredentialsNameChoices,
            CommunicationIntegrationKeyChoices,
        )
        from core.apps.integrations.constants import (  # noqa: PLC0415
            CredentialsNameChoices,
            IntegrationKeyChoices,
        )

        IntegrationKeyChoices.contribute(CommunicationIntegrationKeyChoices)
        CredentialsNameChoices.contribute(CommunicationCredentialsNameChoices)

    def register_to_service_registry(self):
        """
        Register the configured email and SMS log models to service registry, so services can load them.
        """
        from core.apps.communications import (  # noqa: PLC0415
            get_email_log_model,
            get_sms_log_model,
        )
        from core.services.registry import service_log_registry  # noqa: PLC0415

        service_log_registry.register(
            get_email_log_model(), key="communications.emaillog"
        )
        service_log_registry.register(get_sms_log_model(), key="communications.smslog")
