from django.apps import AppConfig


class CommunicationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.communications"
    label = "communications"
    verbose_name = "Communications"

    def ready(self):
        """ """
        self.register_to_service_registry()
        self.register_to_template_registry()

    def register_to_template_registry(self):
        """
        Register the configured email and SMS template models to template registry, so loader can find them
        """
        from core.apps.communications import (  # noqa: PLC0415
            get_email_template_model,
            get_sms_template_model,
        )
        from core.utils.models.registry import template_model_registry  # noqa: PLC0415

        template_model_registry.register(get_email_template_model())
        template_model_registry.register(get_sms_template_model())

    def register_to_service_registry(self):
        """
        Register the configured email and SMS log models to service registry, so services can load them.
        """
        from core.apps.communications import (  # noqa: PLC0415
            get_email_log_model,
            get_sms_log_model,
        )
        from core.services.base import service_log_registry  # noqa: PLC0415

        service_log_registry.register(get_email_log_model())
        service_log_registry.register(get_sms_log_model())
