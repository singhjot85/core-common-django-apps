"""
Default tenant API URL configuration for the core framework.
"""

from core.config.urls.api.api_path_mapping import core_tenant_url_mapping
from core.utils.urls import resolve_and_build_paths

urlpatterns = resolve_and_build_paths(core_tenant_url_mapping)
