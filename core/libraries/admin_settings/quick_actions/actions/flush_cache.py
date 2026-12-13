"""
Flush cache keys from the active tenant namespace.
"""

from django.contrib.admin import AdminSite
from django.http import HttpRequest

from ..base import BaseQuickAction
from ..contracts import (
    ActionSubType,
    PostActionRequest,
    PostActionResponse,
    QuickActionError,
)
from . import cache_backend


class FlushCacheAction(BaseQuickAction):
    """
    Delete cached entries only from the active tenant namespace.
    """

    key = "admin_settings.flush_cache"
    label = "Flush Cache"
    action_sub_type = ActionSubType.ACTION_BUTTON
    requires_confirmation = True
    is_public_scoped = True
    is_tenant_scoped = True
    admin_order = 2

    def has_permission(self, request: HttpRequest, site: AdminSite) -> bool:
        """
        Limit schema-wide cache flushing to superusers on scoped backends.
        """
        return (
            request.user.is_superuser and cache_backend.supports_scoped_cache_actions()
        )

    def post(self, action_request: PostActionRequest) -> PostActionResponse:
        """
        Delete current-schema keys after the executor confirms the request.
        """
        count = cache_backend.cache.delete_pattern("*")
        if count is None:
            raise QuickActionError("Cache flush failed.")
        return PostActionResponse(message=f"Flushed {count} cache keys.")
