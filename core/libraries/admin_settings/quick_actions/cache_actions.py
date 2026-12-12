"""
Provide tenant-scoped cache maintenance actions for both admin sites.
"""

from itertools import islice

from django.core.cache import cache
from django_redis.client.default import glob_escape
from django_redis.exceptions import ConnectionInterrupted
from django_tenants.cache import make_key, reverse_key
from redis.exceptions import RedisError

from .base import BaseQuickAction
from .contracts import (
    ActionSubType,
    GetActionRequest,
    GetActionResponse,
    PostActionRequest,
    PostActionResponse,
    QuickActionError,
)


def _supports_scoped_cache_actions() -> bool:
    """
    Hide maintenance controls unless the cache supports schema-scoped scans.
    """
    # Pattern methods are backend extensions, so check capabilities at this boundary.
    client = getattr(cache, "client", None)
    return (
        cache.key_func is make_key
        and getattr(client, "reverse_key", None) is reverse_key
        and callable(getattr(cache, "iter_keys", None))
        and callable(getattr(cache, "delete_pattern", None))
    )


class InvalidateCacheAction(BaseQuickAction):
    """
    Search and remove one logical key in the current tenant cache namespace.
    """

    key = "admin_settings.invalidate_cache"
    label = "Invalidate Cache"
    action_sub_type = ActionSubType.SEARCH_BAR

    MIN_SEARCH_LIMIT = 3
    MAX_SEARCH_LIMIT = 100

    def has_permission(self, request, site) -> bool:
        """
        Show cache keys only to superusers with a tenant-aware cache backend.
        """
        return request.user.is_superuser and _supports_scoped_cache_actions()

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
            matches = cache.iter_keys(pattern)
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

        deleted = cache.delete(selection_id)
        if deleted is None:
            raise QuickActionError("Cache invalidation failed.")

        if not deleted:
            raise QuickActionError("That cache key no longer exists.")

        return PostActionResponse(message="Cache key invalidated.")


class FlushCacheAction(BaseQuickAction):
    """
    Delete cached entries only from the active tenant namespace.
    """

    key = "admin_settings.flush_cache"
    label = "Flush Cache"
    action_sub_type = ActionSubType.ACTION_BUTTON
    requires_confirmation = True

    def has_permission(self, request, site) -> bool:
        """
        Limit schema-wide cache flushing to superusers on scoped backends.
        """
        return request.user.is_superuser and _supports_scoped_cache_actions()

    def post(self, action_request: PostActionRequest) -> PostActionResponse:
        """
        Delete current-schema keys after an explicit confirmation.
        """
        count = cache.delete_pattern("*")
        if count is None:
            raise QuickActionError("Cache flush failed.")

        return PostActionResponse(message=f"Flushed {count} cache keys.")
