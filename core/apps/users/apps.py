from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UsersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.users"
    label = "users"
    verbose_name = "User Management & Authentication"

    def ready(self) -> None:
        """
        Register system user creation signal, OTP log model, and integration choices.
        """
        from core.apps.users import get_otp_log_model  # noqa: PLC0415
        from core.apps.users.signals import create_system_user_callback  # noqa: PLC0415
        from core.services.registry import service_log_registry  # noqa: PLC0415

        post_migrate.connect(create_system_user_callback, sender=self)
        service_log_registry.register(get_otp_log_model(), key="users.otplog")
        self.contribute_to_integration_choices()
        self.contribute_to_template_choices()

    def contribute_to_template_choices(self) -> None:
        """
        Register user email and SMS template interface types into communications registries.
        """
        from core.apps.communications.constants import (  # noqa: PLC0415
            EmailTemplateInterfaceTypeChoices,
            SMSTemplateInterfaceTypeChoices,
        )
        from core.apps.users.constants import (  # noqa: PLC0415
            UsersEmailTemplateInterfaceTypeChoices,
            UsersSMSTemplateInterfaceTypeChoices,
        )

        EmailTemplateInterfaceTypeChoices.contribute(
            UsersEmailTemplateInterfaceTypeChoices
        )
        SMSTemplateInterfaceTypeChoices.contribute(UsersSMSTemplateInterfaceTypeChoices)

    def contribute_to_integration_choices(self) -> None:
        """
        Register social auth integration keys and credential provider names.

        Contributes ``UsersIntegrationKeyChoices`` and
        ``UsersCredentialsNameChoices`` to the lazy choice registries in
        ``core.apps.integrations.constants``.
        """
        from core.apps.integrations.constants import (  # noqa: PLC0415
            CredentialsNameChoices,
            IntegrationKeyChoices,
        )
        from core.apps.users.constants import (  # noqa: PLC0415
            UsersCredentialsNameChoices,
            UsersIntegrationKeyChoices,
        )

        IntegrationKeyChoices.contribute(UsersIntegrationKeyChoices)
        CredentialsNameChoices.contribute(UsersCredentialsNameChoices)
