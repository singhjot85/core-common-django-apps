from django.apps import AppConfig

from core.libraries.admin_settings.signals import admin_context_ready


class TenantsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.tenants"
    label = "tenants"

    def ready(self):
        """
        Register default branding asset slots and connect tenant admin receivers.
        """
        from core.apps.tenants.constants import (  # noqa: PLC0415
            BrandingAssetSlotChoices,
            DefaultBrandingAssetSlotChoices,
        )
        from core.apps.tenants.recievers import (  # noqa: PLC0415
            add_tenant_admin_context,
        )

        BrandingAssetSlotChoices.contribute(DefaultBrandingAssetSlotChoices)
        admin_context_ready.connect(
            add_tenant_admin_context,
            dispatch_uid="core.tenants.add_tenant_admin_context",
        )
