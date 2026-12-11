from django.contrib import admin
from django.shortcuts import redirect

from .dashboard import AdminShortcut
from .signals import admin_context_ready


class CoreAdminSite(admin.AdminSite):
    """
    Share the admin context extension point across core sites.
    """

    index_template = "admin_settings/index.html"

    def index(self, request, extra_context=None):
        """
        Render the dashboard with shortcuts from the user's available model links.

        Hosts can supply dashboard_shortcuts through admin context.
        """
        response = super().index(request, extra_context)
        context = response.context_data
        if "dashboard_shortcuts" not in context:
            context["dashboard_shortcuts"] = self._dashboard_shortcuts(
                context["app_list"]
            )
        context["dashboard_shortcuts"] = sorted(
            context["dashboard_shortcuts"], key=lambda shortcut: shortcut.order
        )
        return response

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
        return shortcuts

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
