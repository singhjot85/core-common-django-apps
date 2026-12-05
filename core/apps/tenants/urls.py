"""
Versioned URL configuration for the ``tenants`` application.
"""

from django.urls import include, path

from core.apps.tenants.api.views import TenantBrandingViewSet
from core.utils.routers import get_api_router_instance

tenants_router = get_api_router_instance()
tenants_router.register(r"branding", TenantBrandingViewSet, basename="branding")

urlpatterns = [
    path("v1/", include(tenants_router.urls)),
]
