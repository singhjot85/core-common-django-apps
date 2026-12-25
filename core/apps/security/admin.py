"""
Admin registrations for core security models.

Wrapped DEK material is always excluded from admin forms and list views.
"""

from django.contrib import admin

from core.apps.security import get_security_key_model
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site
from core.libraries.admin_settings.utils import CoreAdminBase

SecurityKey = get_security_key_model()


@admin.register(SecurityKey, site=public_admin_site)
@admin.register(SecurityKey, site=private_admin_site)
class SecurityKeyAdmin(CoreAdminBase):
    """
    Read-only metadata admin for schema-local SecurityKey records.
    """

    list_display = (
        "id",
        "version",
        "status",
        "is_primary",
        "algorithm",
        "provider",
        "provider_key_id",
        "created",
        "retired_at",
        "revoked_at",
    )
    list_filter = ("status", "is_primary", "algorithm", "provider")
    search_fields = ("provider_key_id",)
    exclude = ("encrypted_key",)
    readonly_fields = (
        "id",
        "version",
        "status",
        "is_primary",
        "algorithm",
        "provider",
        "provider_key_id",
        "created",
        "modified",
        "retired_at",
        "revoked_at",
    )
