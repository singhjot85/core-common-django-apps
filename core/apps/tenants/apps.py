from django.apps import AppConfig
from django.db.models.signals import post_migrate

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
            ensure_public_tenant_and_domain,
        )

        BrandingAssetSlotChoices.contribute(DefaultBrandingAssetSlotChoices)
        admin_context_ready.connect(
            add_tenant_admin_context,
            dispatch_uid="core.tenants.add_tenant_admin_context",
        )
        post_migrate.connect(
            ensure_public_tenant_and_domain,
            sender=self,
            dispatch_uid="core.tenants.ensure_public_tenant_and_domain",
        )
