"""Mount the optional invoice API alongside the sample tenant routes for flows."""

from django.urls import include, path

urlpatterns = [
    path("", include("core.config.urls.urls")),
    path("api/invoicing/", include("core.apps.invoices.urls")),
]
