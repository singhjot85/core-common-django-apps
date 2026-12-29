"""
Reusable permission classes for Django Admin operations.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from django.db import models
    from django.http import HttpRequest


class CanDownloadDocumentPermission:
    """
    Check whether a user holds the ``can_download_document`` permission.

    Uses ``<app_label>.can_download_document`` derived from the target model
    instance (or explicit ``app_label``). Superusers pass via Django's standard
    ``user.has_perm(...)`` behavior.
    """

    codename = "can_download_document"

    def has_permission(
        self,
        request: "HttpRequest",
        obj: "models.Model | None" = None,
        *,
        app_label: str | None = None,
        field_name: str | None = None,
    ) -> bool:
        """
        Return True only when ``request.user`` has ``can_download_document``.
        """
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False

        resolved_app = obj._meta.app_label if obj is not None else app_label
        if not resolved_app:
            return False

        return bool(user.has_perm(f"{resolved_app}.{self.codename}"))
