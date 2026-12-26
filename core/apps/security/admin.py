"""
Admin registrations for core security models.

Wrapped DEK material is always excluded from admin forms and list views.
Write access (add, change, delete, and editable fields) is restricted to
superusers; other staff users see read-only metadata.
"""

from django.contrib import admin
from django.db import models
from django.http import HttpRequest

from core.apps.security import get_security_key_model
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site
from core.libraries.admin_settings.utils import CoreAdminBase

SecurityKey = get_security_key_model()

_BASE_READONLY_FIELDS = ("id", "created", "modified")
_ALL_METADATA_FIELDS = (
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


@admin.register(SecurityKey, site=public_admin_site)
@admin.register(SecurityKey, site=private_admin_site)
class SecurityKeyAdmin(CoreAdminBase):
    """
    Metadata admin for schema-local SecurityKey records.

    Superusers can add, edit, and delete metadata fields; non-superuser staff
    have read-only access. ``encrypted_key`` is always excluded.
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

    def has_add_permission(self, request: HttpRequest) -> bool:
        """
        Allow adding SecurityKey records only for superusers.
        """
        return bool(request.user and request.user.is_superuser) and (
            super().has_add_permission(request)
        )

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
    ) -> bool:
        """
        Allow editing SecurityKey records only for superusers.
        """
        return bool(request.user and request.user.is_superuser) and (
            super().has_change_permission(request, obj)
        )

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
    ) -> bool:
        """
        Allow deleting SecurityKey records only for superusers.
        """
        return bool(request.user and request.user.is_superuser) and (
            super().has_delete_permission(request, obj)
        )

    def get_readonly_fields(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
    ) -> tuple[str, ...]:
        """
        Keep only audit/ID fields read-only for superusers; lock all for others.
        """
        del obj
        if request.user and request.user.is_superuser:
            return _BASE_READONLY_FIELDS
        return _ALL_METADATA_FIELDS
