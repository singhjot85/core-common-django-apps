"""
Default public API URL configuration for the core framework.
"""

from core.config.urls.api.api_path_mapping import core_public_url_mapping
from core.utils.urls import resolve_and_build_paths

urlpatterns = resolve_and_build_paths(core_public_url_mapping)
