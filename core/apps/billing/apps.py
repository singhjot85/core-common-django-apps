"""
Register the tenant-scoped billing application with Django.
"""

from django.apps import AppConfig


class BillingConfig(AppConfig):
    """
    Identify billing models and admin registration under the billing label.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.billing"
    label = "billing"
    verbose_name = "Billing"

    def ready(self) -> None:
        """
        Register billing email template interface types into communications registries.
        """
        from core.apps.billing.constants import (  # noqa: PLC0415
            BillingEmailTemplateInterfaceTypeChoices,
        )
        from core.apps.communications.constants import (  # noqa: PLC0415
            EmailTemplateInterfaceTypeChoices,
        )

        EmailTemplateInterfaceTypeChoices.contribute(
            BillingEmailTemplateInterfaceTypeChoices
        )
