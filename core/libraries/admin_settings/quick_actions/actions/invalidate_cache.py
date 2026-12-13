"""
Search and remove one cache key from the active tenant namespace.
"""

from itertools import islice

from django.contrib.admin import AdminSite
from django.http import HttpRequest
from django_redis.client.default import glob_escape
from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError

from ..base import BaseQuickAction
from ..contracts import (
    ActionSubType,
    GetActionRequest,
    GetActionResponse,
    PostActionRequest,
    PostActionResponse,
    QuickActionError,
)
from . import cache_backend


class InvalidateCacheAction(BaseQuickAction):
    """
    Search and remove one logical key in the current tenant cache namespace.
    """

    key = "admin_settings.invalidate_cache"
    label = "Invalidate Cache"
    action_sub_type = ActionSubType.SEARCH_BAR
    is_public_scoped = True
    is_tenant_scoped = True
    admin_order = 1

    MIN_SEARCH_LIMIT = 3
    MAX_SEARCH_LIMIT = 100

    def has_permission(self, request: HttpRequest, site: AdminSite) -> bool:
        """
        Show cache keys only to superusers with a tenant-aware backend.
        """
        return (
            request.user.is_superuser and cache_backend.supports_scoped_cache_actions()
        )

    def get(self, action_request: GetActionRequest) -> GetActionResponse:
        """
        Return at most 20 matching logical keys from the active schema.
        """
        query = action_request.data.get("query")
        if (
            not isinstance(query, str)
            or not self.MIN_SEARCH_LIMIT <= len(query.strip()) <= self.MAX_SEARCH_LIMIT
        ):
            raise QuickActionError(
                f"Enter {self.MIN_SEARCH_LIMIT} to {self.MAX_SEARCH_LIMIT} characters."
            )

        pattern = f"*{glob_escape(query.strip())}*"
        try:
            matches = cache_backend.cache.iter_keys(pattern)
            if matches is None:
                raise QuickActionError("Cache search is unavailable.")

            keys = list(islice(matches, 20))
        except (ConnectionInterrupted, RedisError) as exc:
            raise QuickActionError("Cache search is unavailable.") from exc

        return GetActionResponse(
            data={"results": [{"id": key, "label": key} for key in keys]}
        )

    def post(self, action_request: PostActionRequest) -> PostActionResponse:
        """
        Delete a selected key through the current schema's cache key function.
        """
        selection_id = action_request.data.get("selection_id")
        if not isinstance(selection_id, str) or not selection_id:
            raise QuickActionError("Select a cache key first.")

        deleted = cache_backend.cache.delete(selection_id)
        if deleted is None:
            raise QuickActionError("Cache invalidation failed.")
        if not deleted:
            raise QuickActionError("That cache key no longer exists.")
        return PostActionResponse(message="Cache key invalidated.")
