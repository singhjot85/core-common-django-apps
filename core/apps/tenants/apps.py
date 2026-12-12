from django.apps import AppConfig

from core.libraries.admin_settings.signals import admin_context_ready


class TenantsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.tenants"
    label = "tenants"

    def ready(self):
        """
        Connect the tenant admin context receiver after Django loads the apps.
        """
        from core.apps.tenants.signals import add_tenant_admin_context  # noqa: PLC0415

        admin_context_ready.connect(
            add_tenant_admin_context,
            dispatch_uid="core.tenants.add_tenant_admin_context",
        )
