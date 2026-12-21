from django.apps import AppConfig


class CommunicationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.communications"
    label = "communications"
    verbose_name = "Communications"

    def ready(self):
        """Register configured delivery log models."""
        self.register_to_service_registry()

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
