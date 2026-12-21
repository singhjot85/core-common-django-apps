"""
Django AppConfig for the payments integrations sub-app.
"""

from django.apps import AppConfig


class IntegrationsPaymentsConfig(AppConfig):
    """
    AppConfig for the payments integrations sub-app.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.integrations.payments"
    label = "integrations_payments"
    verbose_name = "Integrations Payments"

    def ready(self):
        """Register the configured payment log model for service dispatch."""
        from core.apps.integrations.payments import (  # noqa: PLC0415
            get_payment_log_model,
        )
        from core.services.registry import service_log_registry  # noqa: PLC0415

        service_log_registry.register(
            get_payment_log_model(), key="payments.paymentlog"
        )
