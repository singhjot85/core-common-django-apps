"""
Default tenant API URL configuration for the core framework.
"""

from django.urls import path

from core.config.health import HealthCheckView
from core.config.urls.api.api_path_mapping import core_tenant_url_mapping
from core.utils.urls import resolve_and_build_paths

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="health-check"),
    *resolve_and_build_paths(core_tenant_url_mapping),
]
