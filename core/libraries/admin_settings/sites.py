"""
Provide public and tenant admin sites with scoped dashboard contributions.
"""

from functools import partial
from typing import Any

from django.contrib import admin
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.urls.resolvers import URLPattern, URLResolver

from core.utils.registry import ClassRegistry

from .admin_stats import AdminStatsInput, AdminStatsOutput
from .admin_stats.views import refresh_stat
from .dashboard import AdminShortcut
from .quick_actions import BaseQuickAction
from .quick_actions.views import execute_action
from .registry import (
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
    admin_stat_public_registry,
    admin_stat_tenant_registry,
)
from .signals import admin_context_ready


class CoreAdminSite(admin.AdminSite):
    """
    Share dashboard rendering, scoped APIs, and context signals across sites.
    """

    index_template = "admin_settings/index.html"
    admin_stat_registry: ClassRegistry = ClassRegistry()
    quick_action_registry: ClassRegistry = ClassRegistry()
    admin_stat_keys: tuple[str, ...] | None = None
    quick_action_keys: tuple[str, ...] | None = None

    def get_urls(self) -> list[URLPattern | URLResolver]:
        """
        Expose quick action and stat endpoints through admin access checks.
        """
        return [
            path(
                "quick-actions/<str:key>/execute/",
                self.admin_view(partial(execute_action, site=self)),
                name="quick_action_execute",
            ),
            path(
                "admin-stats/<str:key>/refresh/",
                self.admin_view(partial(refresh_stat, site=self)),
                name="admin_stat_refresh",
            ),
            *super().get_urls(),
        ]

    def get_admin_stat_keys(self, request: HttpRequest) -> tuple[str, ...]:
        """
        Return the stat keys selected for this admin dashboard.
        """
        return self.admin_stat_keys or ()

    def get_quick_action_keys(self, request: HttpRequest) -> tuple[str, ...]:
        """
        Return the action keys available on this dashboard and its API.

        Hosts can override this method for request-specific action selection.
        """
        return self.quick_action_keys or ()

    def index(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> TemplateResponse:
        """
        Render permitted shortcuts, quick actions, and stats on the dashboard.

        Hosts can override _dashboard_shortcuts() and select providers through
        the site key methods.
        """
        response = super().index(request, extra_context)
        context = response.context_data
        context["dashboard_shortcuts"] = self._dashboard_shortcuts(context["app_list"])
        context["dashboard_quick_actions"] = [
            action
            for key in self.get_quick_action_keys(request)
            if (action := self._visible_quick_action(request, key)) is not None
        ]
        context["dashboard_stats"] = self._dashboard_stats(request)
        return response

    def _dashboard_stats(self, request: HttpRequest) -> list[AdminStatsOutput]:
        """
        Validate order clashes before evaluating permitted stat providers.
        """
        classes = []
        orders = {}
        for key in self.get_admin_stat_keys(request):
            stat_class = self.admin_stat_registry.get(key)
            if stat_class is None:
                raise ValueError(f"Admin stat {key!r} is not registered.")
            if other_key := orders.get(stat_class.admin_order):
                raise ValueError(
                    f"Admin stats {other_key!r} and {key!r} share order "
                    f"{stat_class.admin_order}."
                )
            orders[stat_class.admin_order] = key
            classes.append(stat_class)

        stat_input = AdminStatsInput(request, self)
        return [
            stat.get_response()
            for stat_class in sorted(classes, key=lambda cls: cls.admin_order)
            if (stat := stat_class(stat_input)).has_permission()
        ]

    def _visible_quick_action(
        self, request: HttpRequest, key: str
    ) -> BaseQuickAction | None:
        """
        Return a registered action only when its permission hook allows it.
        """
        action_class = self.quick_action_registry.get(key)
        if action_class is None:
            raise ValueError(f"Quick action {key!r} is not registered.")
        action = action_class()
        return action if action.has_permission(request, self) else None

    def _dashboard_shortcuts(
        self, app_list: list[dict[str, Any]]
    ) -> list[AdminShortcut]:
        """
        Return available model links with a shortcut order, sorted by order.
        """
        shortcuts = []
        for app in app_list:
            for model in app["models"]:
                # A host-supplied model list can include links without a ModelAdmin.
                model_admin = self._registry.get(model.get("model"))
                order = getattr(model_admin, "dashboard_shortcut_order", None)
                if order is not None and model["admin_url"]:
                    shortcuts.append(
                        AdminShortcut(model["admin_url"], model["name"], order)
                    )
        return sorted(shortcuts, key=lambda shortcut: shortcut.order)

    def each_context(self, request: HttpRequest) -> dict[str, Any]:
        """
        Build the request's admin context and apply receiver overrides.

        Merge returned mappings after dispatch so hosts can override defaults
        added to the context by other receivers.

        Side effects:
            Sends ``admin_context_ready`` to registered receivers.
        """
        context = super().each_context(request)
        responses = admin_context_ready.send(
            sender=type(self), site=self, request=request, context=context
        )
        for _, overrides in responses:
            if overrides is not None:
                context.update(overrides)
        return context


class PublicAdminSite(CoreAdminSite):
    """
    Show providers registered for the public schema.
    """

    site_header = "Public Administration"
    site_title = "Public Admin"
    index_title = "Public Portal"
    admin_stat_registry = admin_stat_public_registry
    quick_action_registry = admin_quick_action_public_registry

    def get_admin_stat_keys(self, request: HttpRequest) -> tuple[str, ...]:
        """
        Return stat keys registered for the public dashboard.
        """
        if self.admin_stat_keys is not None:
            return self.admin_stat_keys
        return tuple(self.admin_stat_registry.keys)

    def get_quick_action_keys(self, request: HttpRequest) -> tuple[str, ...]:
        """
        Return action keys registered for the public dashboard.
        """
        if self.quick_action_keys is not None:
            return self.quick_action_keys
        return tuple(self.quick_action_registry.keys)

    def login(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        """
        Redirect authenticated staff to the dashboard; show other users login.
        """
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(f"{self.name}:index")

        return super().login(request, extra_context=extra_context)


public_admin_site = PublicAdminSite(name="public_admin")


class TenantAdminSite(CoreAdminSite):
    """
    Show providers registered for tenant schemas.
    """

    site_header = "Tenant Administration"
    site_title = "Tenant Admin"
    index_title = "Tenant Portal"
    admin_stat_registry = admin_stat_tenant_registry
    quick_action_registry = admin_quick_action_tenant_registry

    def get_admin_stat_keys(self, request: HttpRequest) -> tuple[str, ...]:
        """
        Return stat keys registered for the tenant dashboard.
        """
        if self.admin_stat_keys is not None:
            return self.admin_stat_keys
        return tuple(self.admin_stat_registry.keys)

    def get_quick_action_keys(self, request: HttpRequest) -> tuple[str, ...]:
        """
        Return action keys registered for the tenant dashboard.
        """
        if self.quick_action_keys is not None:
            return self.quick_action_keys
        return tuple(self.quick_action_registry.keys)

    def login(
        self, request: HttpRequest, extra_context: dict[str, Any] | None = None
    ) -> HttpResponse:
        """
        Redirect authenticated staff to the dashboard; show other users login.
        """
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(f"{self.name}:index")

        return super().login(request, extra_context=extra_context)


private_admin_site = TenantAdminSite(name="private_admin")
