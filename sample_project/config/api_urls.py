"""
API URL configuration for ``sample_project``.
"""

from core.config.urls.api.api_path_mapping import core_tenant_url_mapping
from core.utils.urls import resolve_and_build_paths

sample_api_url_mapping = (*core_tenant_url_mapping,)

urlpatterns = resolve_and_build_paths(sample_api_url_mapping)
