from functools import partial

from django.contrib import admin
from django.shortcuts import redirect
from django.urls import path

from .dashboard import AdminShortcut
from .quick_actions import action_registry
from .quick_actions.cache_actions import FlushCacheAction, InvalidateCacheAction
from .quick_actions.views import execute_action
from .signals import admin_context_ready


class CoreAdminSite(admin.AdminSite):
    """
    Share admin context and quick action endpoints across core sites.
    """

    index_template = "admin_settings/index.html"
    quick_action_keys = (InvalidateCacheAction.key, FlushCacheAction.key)

    def get_urls(self):
        """
        Expose one action endpoint through this site's admin access checks.
        """
        return [
            path(
                "quick-actions/<str:key>/execute/",
                self.admin_view(partial(execute_action, site=self)),
                name="quick_action_execute",
            ),
            *super().get_urls(),
        ]

    def get_quick_action_keys(self, request):
        """
        Return the action keys available on this dashboard and its API.

        Hosts can override this method for request-specific action selection.
        """
        return self.quick_action_keys

    def index(self, request, extra_context=None):
        """
        Render permitted shortcuts and quick actions on the dashboard.

        Hosts can override _dashboard_shortcuts() and select quick actions
        through get_quick_action_keys().
        """
        response = super().index(request, extra_context)
        context = response.context_data
        context["dashboard_shortcuts"] = self._dashboard_shortcuts(context["app_list"])
        context["dashboard_quick_actions"] = [
            action
            for key in self.get_quick_action_keys(request)
            if (action := self._visible_quick_action(request, key)) is not None
        ]
        return response

    def _visible_quick_action(self, request, key):
        """
        Return a registered action only when its permission hook allows it.
        """
        action_class = action_registry.get(key)
        if action_class is None:
            raise ValueError(f"Quick action {key!r} is not registered.")
        action = action_class()
        return action if action.has_permission(request, self) else None

    def _dashboard_shortcuts(self, app_list):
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

    def each_context(self, request):
        """
        Build the request's admin context and apply receiver overrides.

        Merge returned mappings after dispatch so hosts can override defaults
        added to the context by other receivers.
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
    site_header = "Public Administration"
    site_title = "Public Admin"
    index_title = "Public Portal"

    def login(self, request, extra_context=None):
        """
        If user is already logged in redirect to admin index, otherwise render standard login.
        """
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(f"{self.name}:index")

        return super().login(request, extra_context=extra_context)


public_admin_site = PublicAdminSite(name="public_admin")


class TenantAdminSite(CoreAdminSite):
    site_header = "Tenant Administration"
    site_title = "Tenant Admin"
    index_title = "Tenant Portal"

    def login(self, request, extra_context=None):
        """
        If user is already logged in redirect to admin index, otherwise render standard login.
        """
        if request.user.is_authenticated and request.user.is_staff:
            return redirect(f"{self.name}:index")

        return super().login(request, extra_context=extra_context)


private_admin_site = TenantAdminSite(name="private_admin")
