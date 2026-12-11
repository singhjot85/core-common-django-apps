from django.contrib import admin
from django.shortcuts import redirect

from .signals import admin_context_ready


class CoreAdminSite(admin.AdminSite):
    """
    Share the admin context extension point across core sites.
    """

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
