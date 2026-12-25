"""
Admin site registrations for core integrations and credentials management.

Plaintext credential ``details`` are excluded from ``CredentialsManagerAdmin``
forms, list views, and readonly fields.
"""

from django.contrib import admin

from core.apps.integrations import get_credentials_manager_model, get_integration_model
from core.libraries.admin_settings.sites import private_admin_site
from core.libraries.admin_settings.utils import CoreAdminBase

Integration = get_integration_model()
CredentialsManager = get_credentials_manager_model()


@admin.register(Integration, site=private_admin_site)
class IntegrationAdmin(CoreAdminBase):
    """
    Admin configuration for the Integration model on the private tenant site.
    """

    list_display = (
        "id",
        "label",
        "integration_key",
        "is_active",
        "mock",
        "has_webhooks",
    )
    list_filter = ("integration_key", "is_active", "mock", "has_webhooks")
    search_fields = ("label",)


@admin.register(CredentialsManager, site=private_admin_site)
class CredentialsManagerAdmin(CoreAdminBase):
    """
    Admin configuration for the CredentialsManager model on the private tenant site.
    """

    list_display = ("id", "name", "security_key", "expires_on", "created")
    list_filter = ("name",)
    search_fields = ("name",)
    exclude = ("details",)
    readonly_fields = ("id", "security_key", "created", "modified")
