"""
Admin registrations for core security models.

Wrapped DEK material is always excluded from admin forms and list views.
Write access (add, change, delete, and editable fields) is restricted to
superusers; other staff users see read-only metadata.
"""

import os

from django.contrib import admin, messages
from django.db import models
from django.db.models import QuerySet
from django.http import HttpRequest

from core.apps.security import get_security_key_model
from core.apps.security.constants import DEK_BYTES, KeyStatus
from core.apps.security.exceptions import SecurityError
from core.apps.security.services.rotation import KeyRotationService
from core.apps.security.utils import get_key_provider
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
    actions = ("retire_selected_keys", "revoke_selected_keys")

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

    def save_model(
        self,
        request: HttpRequest,
        obj: models.Model,
        form: object,
        change: bool,
    ) -> None:
        """
        Generate and wrap a real DEK when creating a SecurityKey via admin.

        Because ``encrypted_key`` is excluded from the admin form, saving a new
        row without this hook would persist an empty string and fail on unwrap
        with ``KeyProviderError: Malformed wrapped DEK envelope.``.
        """
        if not obj.encrypted_key:
            provider = get_key_provider(obj.provider)
            raw_dek = os.urandom(DEK_BYTES)
            obj.encrypted_key = provider.wrap_key(raw_dek, obj.provider_key_id)
        super().save_model(request, obj, form, change)

    @admin.action(
        description="Retire selected ACTIVE primary DEK (rotates replacement)",
        permissions=("change",),
    )
    def retire_selected_keys(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        """
        Retire selected ACTIVE primary keys and atomically promote replacements.

        Delegates to ``KeyRotationService.rotate_primary_key()`` so advisory
        locks, monotonic versioning, and cache invalidation apply consistently.
        """
        if not (request.user and request.user.is_superuser):
            self.message_user(
                request,
                "Only superusers can retire security keys.",
                level=messages.ERROR,
            )
            return

        rotation = KeyRotationService()
        for key in queryset.order_by("version"):
            if key.status != KeyStatus.ACTIVE or not key.is_primary:
                self.message_user(
                    request,
                    f"Skipped {key}: only ACTIVE primary keys can be retired.",
                    level=messages.WARNING,
                )
                continue
            try:
                new_primary, old_retired = rotation.rotate_primary_key()
            except SecurityError as exc:
                self.message_user(
                    request,
                    f"Failed to retire {key}: {exc}",
                    level=messages.ERROR,
                )
                continue
            self.message_user(
                request,
                f"Retired v{old_retired.version}; promoted v{new_primary.version} as ACTIVE primary.",
                level=messages.SUCCESS,
            )

    @admin.action(
        description="Revoke selected DEK(s) (begin planned migration & revocation)",
        permissions=("change",),
    )
    def revoke_selected_keys(
        self,
        request: HttpRequest,
        queryset: QuerySet,
    ) -> None:
        """
        Begin planned revocation for selected keys and queue Celery migration tasks.

        Delegates to ``KeyRotationService.begin_revocation()`` and
        ``queue_revocation_tasks()``. Active primary keys are automatically
        replaced before entering ``REVOKING``.
        """
        if not (request.user and request.user.is_superuser):
            self.message_user(
                request,
                "Only superusers can revoke security keys.",
                level=messages.ERROR,
            )
            return

        rotation = KeyRotationService()
        for key in queryset.order_by("version"):
            try:
                revoking = rotation.begin_revocation(key.pk, replace_primary=True)
                queued_models = rotation.queue_revocation_tasks(revoking.pk)
            except SecurityError as exc:
                self.message_user(
                    request,
                    f"Failed to revoke {key}: {exc}",
                    level=messages.ERROR,
                )
                continue
            if queued_models:
                detail = f"queued migration for {', '.join(queued_models)}"
            else:
                detail = "queued finalization"
            self.message_user(
                request,
                f"Started revocation for SecurityKey v{revoking.version} ({detail}).",
                level=messages.SUCCESS,
            )
