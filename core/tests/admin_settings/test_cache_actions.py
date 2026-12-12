"""
Verify the bundled cache actions stay inside the active schema namespace.
"""

import json
from fnmatch import fnmatch
from types import SimpleNamespace

import pytest
from django.db import connection
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse
from django_redis.cache import RedisCache
from django_tenants.cache import make_key, reverse_key
from django_tenants.utils import schema_context
from redis.exceptions import RedisError

from core.apps.users.factories import UserFactory
from core.config.settings.base import CACHES as CORE_CACHES
from core.config.settings.databases import DEFAULT_CACHE_DATABASE
from core.libraries.admin_settings.quick_actions import (
    ActionSubType,
    GetActionRequest,
    PostActionRequest,
    QuickActionError,
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
)
from core.libraries.admin_settings.quick_actions.actions import (
    FlushCacheAction,
    InvalidateCacheAction,
    cache_backend,
)
from core.libraries.admin_settings.sites import private_admin_site


class ScopedCache:
    """
    Model only the tenant-scoped cache operations used by these actions.
    """

    key_func = staticmethod(make_key)
    client = SimpleNamespace(reverse_key=reverse_key)

    def __init__(self):
        """
        Seed the same logical key in separate schema namespaces.
        """
        self.origin_schema = connection.schema_name
        self.values = {
            self.origin_schema: {"shared-key", "public-key"},
            "tenant_one": {"shared-key", "tenant-key"},
        }

    def iter_keys(self, pattern):
        """
        Yield only logical keys from the current schema matching a pattern.
        """
        return (
            key for key in self.values[connection.schema_name] if fnmatch(key, pattern)
        )

    def delete(self, key):
        """
        Remove one current-schema key and report whether it existed.
        """
        keys = self.values[connection.schema_name]
        if key not in keys:
            return False
        keys.remove(key)
        return True

    def delete_pattern(self, pattern):
        """
        Remove matching keys in the current schema and report their count.
        """
        keys = self.values[connection.schema_name]
        matches = {key for key in keys if fnmatch(key, pattern)}
        keys.difference_update(matches)
        return len(matches)


@pytest.fixture
def scoped_cache(monkeypatch):
    """
    Replace only the cache backend used by bundled actions in this test.
    """
    cache = ScopedCache()
    monkeypatch.setattr(cache_backend, "cache", cache)
    return cache


def action_request(action, method, data):
    """
    Build a hook contract with a superuser request.
    """
    request = RequestFactory().get("/admin/")
    request.user = UserFactory.build(is_staff=True, is_superuser=True)
    contract = GetActionRequest if method == "GET" else PostActionRequest
    return contract(
        action.key, action.action_sub_type, data, request, private_admin_site
    )


def test_bundled_cache_actions_register_on_import():
    """
    Register both built-in actions without running cache operations.
    """
    for registry in (
        admin_quick_action_public_registry,
        admin_quick_action_tenant_registry,
    ):
        assert registry.get(InvalidateCacheAction.key) is InvalidateCacheAction
        assert registry.get(FlushCacheAction.key) is FlushCacheAction
    assert InvalidateCacheAction.action_sub_type == ActionSubType.SEARCH_BAR
    assert FlushCacheAction.action_sub_type == ActionSubType.ACTION_BUTTON


def test_redis_cache_config_reverses_tenant_keys():
    """
    Keep discovered logical keys usable for deletion with the tenant prefix.
    """
    assert (
        CORE_CACHES[DEFAULT_CACHE_DATABASE]["REVERSE_KEY_FUNCTION"]
        == "django_tenants.cache.reverse_key"
    )
    assert reverse_key(make_key("shared-key", "", 1)) == "shared-key"
    backend = RedisCache(
        "redis://localhost:6379/0", CORE_CACHES[DEFAULT_CACHE_DATABASE]
    )
    assert backend.client.reverse_key is reverse_key


def test_invalidate_cache_searches_and_deletes_only_current_schema(scoped_cache):
    """
    Keep a same-named public cache key when invalidating a tenant key.
    """
    action = InvalidateCacheAction()

    with schema_context("tenant_one"):
        request = action_request(action, "GET", {"query": "shared"})
        assert action.has_permission(request.request, private_admin_site)
        result = action.get(request)
        deleted = action.post(
            action_request(action, "POST", {"selection_id": "shared-key"})
        )

    assert result.data == {"results": [{"id": "shared-key", "label": "shared-key"}]}
    assert deleted.message == "Cache key invalidated."
    assert "shared-key" not in scoped_cache.values["tenant_one"]
    assert "shared-key" in scoped_cache.values[scoped_cache.origin_schema]


def test_flush_cache_preserves_other_schemas(scoped_cache):
    """
    Delete only current-schema keys when the executor has confirmed the action.
    """
    action = FlushCacheAction()

    with schema_context("tenant_one"):
        result = action.post(action_request(action, "POST", {"confirmed": True}))

    assert result.message == "Flushed 2 cache keys."
    assert scoped_cache.values["tenant_one"] == set()
    assert scoped_cache.values[scoped_cache.origin_schema] == {
        "shared-key",
        "public-key",
    }


def test_cache_controls_hide_for_unscoped_backend(scoped_cache):
    """
    Deny maintenance when the cache no longer uses tenant-aware keys.
    """
    scoped_cache.key_func = lambda key, prefix, version: key
    request = action_request(FlushCacheAction, "POST", {"confirmed": True})

    assert not FlushCacheAction().has_permission(request.request, private_admin_site)


def test_cache_search_reports_backend_failure(scoped_cache, monkeypatch):
    """
    Return a user-safe error when a cache scan fails.
    """

    def broken_scan(pattern):
        """
        Raise the cache client's connection error.
        """
        raise RedisError("connection unavailable")

    monkeypatch.setattr(scoped_cache, "iter_keys", broken_scan)
    action = InvalidateCacheAction()

    with schema_context("tenant_one"):
        with pytest.raises(QuickActionError, match="Cache search is unavailable"):
            action.get(action_request(action, "GET", {"query": "shared"}))


@pytest.mark.django_db
def test_bundled_invalidation_runs_through_public_admin_endpoint(
    scoped_cache, settings
):
    """
    Execute the built-in search and deletion through the shared admin API.
    """
    middleware = [
        name
        for name in settings.MIDDLEWARE
        if name != "django_tenants.middleware.main.TenantMainMiddleware"
    ]
    with override_settings(
        MIDDLEWARE=middleware, ROOT_URLCONF=settings.PUBLIC_SCHEMA_URLCONF
    ):
        client = Client()
        client.force_login(UserFactory(is_staff=True, is_superuser=True))
        url = reverse(
            "public_admin:quick_action_execute", args=[InvalidateCacheAction.key]
        )
        envelope = {
            "action_key": InvalidateCacheAction.key,
            "action_type": "GET",
            "action_sub_type": "search_bar",
            "data": json.dumps({"query": "shared"}),
        }

        found = client.get(url, envelope)
        envelope["action_type"] = "POST"
        envelope["data"] = {"selection_id": "shared-key"}
        deleted = client.post(
            url, data=json.dumps(envelope), content_type="application/json"
        )

    assert found.status_code == 200
    assert found.json()["data"]["results"] == [
        {"id": "shared-key", "label": "shared-key"}
    ]
    assert deleted.status_code == 200
    assert "shared-key" not in scoped_cache.values[scoped_cache.origin_schema]
    assert "shared-key" in scoped_cache.values["tenant_one"]
