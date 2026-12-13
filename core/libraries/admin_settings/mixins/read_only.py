"""
Apply per-model read-only settings to Django model admins.
"""

from collections.abc import Callable
from typing import Any

from django.contrib import admin
from django.db import models
from django.http import HttpRequest

from core.libraries.admin_settings import get_admin_settings_model

AdminSettings = get_admin_settings_model()
AdminAction = tuple[Callable[..., Any], str, str]


class ReadOnlyMixin(admin.ModelAdmin):
    """
    Deny ordinary admin writes when read-only is enabled for this model.

    CoreAdminBase already includes this mixin. When composing it with another
    ModelAdmin base, put the mixin first so Django uses its permission hooks.
    """

    def is_read_only(self, request: HttpRequest) -> bool:
        """
        Read the active schema's flag once per admin per request.

        An absent settings row leaves normal Django permissions in effect.
        """
        if not hasattr(request, "_core_admin_read_only"):
            request._core_admin_read_only = {}

        flags = request._core_admin_read_only
        if self not in flags:
            flags[self] = AdminSettings.objects.filter(
                content_type__app_label=self.opts.app_label,
                content_type__model=self.opts.model_name,
                read_only=True,
            ).exists()
        return flags[self]

    def has_add_permission(self, request: HttpRequest) -> bool:
        """
        Allow creation only when Django permits it and read-only is disabled.
        """
        return not self.is_read_only(request) and super().has_add_permission(request)

    def has_change_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """
        Allow form edits only when Django permits them and read-only is disabled.
        """
        return not self.is_read_only(request) and super().has_change_permission(
            request, obj
        )

    def has_delete_permission(
        self, request: HttpRequest, obj: models.Model | None = None
    ) -> bool:
        """
        Allow deletion only when Django permits it and read-only is disabled.
        """
        return not self.is_read_only(request) and super().has_delete_permission(
            request, obj
        )

    def _filter_actions_by_permissions(
        self, request: HttpRequest, actions: list[AdminAction]
    ) -> list[AdminAction]:
        """
        Keep custom actions with their declared permissions in read-only mode.

        The built-in bulk delete action is always excluded.
        """
        if not self.is_read_only(request):
            return super()._filter_actions_by_permissions(request, actions)

        # Keep each custom action's original permission checks. Bulk delete
        # would give users an alternate path around the ordinary delete lock.
        base = super()
        write_permissions = {"add", "change", "delete"}
        allowed: list[AdminAction] = []
        for action in actions:
            func, name, _ = action
            if name == "delete_selected":
                continue
            permissions = getattr(func, "allowed_permissions", None)
            if permissions is None or any(
                getattr(
                    base if permission in write_permissions else self,
                    f"has_{permission}_permission",
                )(request)
                for permission in permissions
            ):
                allowed.append(action)
        return allowed
