"""
Provide public and tenant admin sites with scoped dashboard contributions.
"""

import typing
from functools import partial
from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import REDIRECT_FIELD_NAME, logout as auth_logout
from django.shortcuts import redirect
from django.urls import path

from core.config.middlewares.jwt_cookie_auth import JWTCookieAuthenticationMiddleware
from core.libraries.admin_settings.admin_stats import AdminStatsInput, AdminStatsOutput
from core.libraries.admin_settings.admin_stats.views import refresh_stat
from core.libraries.admin_settings.dashboard import AdminShortcut
from core.libraries.admin_settings.quick_actions.views import execute_action
from core.libraries.admin_settings.registry import (
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
    admin_stat_public_registry,
    admin_stat_tenant_registry,
)
from core.libraries.admin_settings.signals import admin_context_ready, admin_urls_ready
from core.utils.views.template import is_safe_redirect_url

if typing.TYPE_CHECKING:
    from django.http import HttpRequest, HttpResponse
    from django.template.response import TemplateResponse

    from core.libraries.admin_settings.admin_stats import BaseAdminStats
    from core.libraries.admin_settings.quick_actions import BaseQuickAction
    from core.utils.registry import ClassRegistry


class CoreAdminSite(admin.AdminSite):
    """
    Share dashboard rendering, scoped APIs, and context signals across sites.
    """

    index_template = "admin_settings/index.html"
    app_index_template = "admin_settings/app_index.html"
    admin_stat_registry: "ClassRegistry"
    quick_action_registry: "ClassRegistry"

    def __init__(self, name=...):
        super().__init__(name)
        if not self.admin_stat_registry:
            self.admin_stat_registry = {}

        if not self.quick_action_registry:
            self.quick_action_registry = {}

    def get_urls(self) -> list:
        """
        Expose built-in endpoints and URLs contributed by signal receivers.

        Side effects:
            Sends ``admin_urls_ready`` to registered receivers.
        """
        extra_urls = []
        responses = admin_urls_ready.send(sender=type(self), site=self)
        for _, urlpatterns in responses:
            if urlpatterns is not None:
                extra_urls.extend(urlpatterns)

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
            *extra_urls,
            *super().get_urls(),
        ]

    def get_admin_stat_keys(self, request: "HttpRequest") -> tuple[str, ...]:
        """
        Return the stat keys selected for this admin dashboard.

        Args:
            request (HttpRequest): The request object.

        Returns:
            tuple: The selected stat keys.
        """
        return tuple(self.admin_stat_registry.keys)

    def get_quick_action_keys(self, request: "HttpRequest") -> tuple[str, ...]:
        """
        Return the action keys available on this dashboard and its API.

        Hosts can override this method for request-specific action selection.
        """
        return tuple(self.quick_action_registry.keys)

    def index(
        self, request: "HttpRequest", extra_context: dict[str, Any] | None = None
    ) -> "TemplateResponse":
        """
        - Render permitted shortcuts, quick actions, and stats on the dashboard.
        - Hosts can override _dashboard_shortcuts() and select providers through
        the site key methods.

        Args:
            request (HttpRequest): The request object.
            extra_context (dict, optional): Additional context
              Defaults to None.

        Returns:
           TemplateResponse: The rendered template response.
        """
        response = super().index(request, extra_context)
        context = response.context_data
        context["dashboard_shortcuts"] = self._get_dashboard_shortcuts(
            context["app_list"]
        )
        context["dashboard_quick_actions"] = self._get_dashboard_quick_actions(request)
        context["dashboard_stats"] = self._get_dashboard_stats(request)
        return response

    @staticmethod
    def _validate_class_ordering(
        registry_keys: tuple[str], registry_obj: "ClassRegistry"
    ) -> list[type["BaseAdminStats"], type["BaseQuickAction"]]:
        classes = []
        orders = {}
        for key in registry_keys:
            kls: typing.Union[type["BaseAdminStats"], type["BaseQuickAction"]] = (
                registry_obj.get(key)
            )
            if kls is None:
                raise ValueError(f"{key!r} is not registered.")

            if other_key := orders.get(kls.admin_order):
                raise ValueError(
                    f"Admin stats {other_key!r} and {key!r} share order "
                    f"{kls.admin_order}."
                )

            orders[kls.admin_order] = key
            classes.append(kls)

        return classes

    def _get_dashboard_stats(self, request: "HttpRequest") -> list[AdminStatsOutput]:
        """
        Validate order clashes before evaluating permitted stat providers.
        """
        classes = self._validate_class_ordering(
            self.get_admin_stat_keys(request), self.admin_stat_registry
        )

        # Build stat responses
        stat_responses = []
        stat_input = AdminStatsInput(request, self)
        for StatClass in sorted(classes, key=lambda cls: cls.admin_order):
            stat: "BaseAdminStats" = StatClass(stat_input)
            if stat.has_permission():
                stat_responses.append(stat.get_response())

        return stat_responses

    def _get_dashboard_quick_actions(
        self, request: "HttpRequest"
    ) -> list["BaseQuickAction"]:
        """
        Return a registered action only when its permission hook allows it.

        Args:
           request (HttpRequest): The request object.

        Returns:
           list: The registered action only when its permission hook allows it.
        """
        classes = self._validate_class_ordering(
            self.get_quick_action_keys(request), self.quick_action_registry
        )

        quick_actions = []
        for ActionClass in sorted(classes, key=lambda cls: cls.admin_order):
            action: "BaseQuickAction" = ActionClass()
            if action.has_permission(request, self):
                quick_actions.append(action)

        return quick_actions

    def _get_dashboard_shortcuts(
        self, app_list: list[dict[str, Any]]
    ) -> list[AdminShortcut]:
        """
        Return available model links with a shortcut order, sorted by order.

        Args:
            app_list (list[dict[str, Any]]): The list of apps from the site registry.

        Returns:
            list[AdminShortcut]: The available model links with a shortcut order, sorted by order.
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

    def each_context(self, request: "HttpRequest") -> dict[str, Any]:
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

    def login(
        self, request: "HttpRequest", extra_context: dict[str, Any] | None = None
    ) -> "HttpResponse":
        """
        Redirect authenticated staff to the dashboard and unauthenticated users to LOGIN_URL.

        Authenticated non-staff users stay on Django's login view to avoid a redirect loop
        when ``next`` points back to the admin.
        """
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(f"{self.name}:index")

        if request.user.is_authenticated:
            return super().login(request, extra_context=extra_context)

        return redirect(self._build_default_login_url(request))

    @staticmethod
    def _build_default_login_url(request: "HttpRequest") -> str:
        """
        Build the default login redirect URL, preserving a safe ``next`` parameter.
        """
        login_url = settings.LOGIN_URL
        next_url = (
            request.GET.get(REDIRECT_FIELD_NAME)
            or request.POST.get(REDIRECT_FIELD_NAME)
            or ""
        ).strip()

        if next_url and is_safe_redirect_url(request, next_url, same_hosts_only=True):
            return f"{login_url}?{urlencode({REDIRECT_FIELD_NAME: next_url})}"

        return login_url

    def logout(
        self, request: "HttpRequest", extra_context: dict[str, Any] | None = None
    ) -> "HttpResponse":
        """
        Invalidate the session, clear session and JWT auth cookies, and redirect to root.
        """
        auth_logout(request)
        response = redirect("/")
        response.delete_cookie(
            settings.SESSION_COOKIE_NAME,
            path=settings.SESSION_COOKIE_PATH,
            domain=settings.SESSION_COOKIE_DOMAIN,
            samesite=settings.SESSION_COOKIE_SAMESITE,
        )
        return JWTCookieAuthenticationMiddleware.clear_auth_cookies(response)


class PublicAdminSite(CoreAdminSite):
    """
    Show providers registered for the public schema.
    """

    site_header = "Public Administration"
    site_title = "Public Admin"
    index_title = "Public Portal"
    admin_stat_registry = admin_stat_public_registry
    quick_action_registry = admin_quick_action_public_registry


class TenantAdminSite(CoreAdminSite):
    """
    Show providers registered for tenant schemas.
    """

    site_header = "Tenant Administration"
    site_title = "Tenant Admin"
    index_title = "Tenant Portal"
    admin_stat_registry = admin_stat_tenant_registry
    quick_action_registry = admin_quick_action_tenant_registry


public_admin_site = PublicAdminSite(name="public_admin")
private_admin_site = TenantAdminSite(name="private_admin")
