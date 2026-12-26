"""
Admin site registrations for core integrations and credentials management.

``CredentialsManagerAdmin`` uses ``EncryptedFieldAdminMixin`` so ``details``
displays encrypted ciphertext by default and only users holding
``security.decrypt_encrypted_fields`` can use the Decrypt/Encrypt toggle.
"""

from django.contrib import admin

from core.apps.integrations import get_credentials_manager_model, get_integration_model
from core.apps.security.admin_mixins import EncryptedFieldAdminMixin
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
class CredentialsManagerAdmin(EncryptedFieldAdminMixin, CoreAdminBase):
    """
    Admin configuration for the CredentialsManager model on the private tenant site.
    """

    list_display = ("id", "name", "security_key", "expires_on", "created")
    list_filter = ("name",)
    search_fields = ("name",)
    readonly_fields = ("id", "security_key", "created", "modified")
