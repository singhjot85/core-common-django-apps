"""
Tests for URL pattern resolution and explicit route building in `core.utils.urls`.
"""

import importlib

import pytest
from django.urls import URLResolver, resolve, reverse
from rest_framework import viewsets
from rest_framework.routers import DefaultRouter, SimpleRouter
from rest_framework_nested.routers import (
    NestedDefaultRouter,
    NestedSimpleRouter,
)

import core.config.urls.public_urls
import core.config.urls.urls
import sample_project.config.api_protected
import sample_project.config.api_urls
from core.config.urls.api.api_path_mapping import core_tenant_url_mapping
from core.utils.routers import get_api_router_instance, get_nested_api_router_instance
from core.utils.urls import resolve_and_build_paths, resolve_root_view

core_api_url_patterns = resolve_and_build_paths(core_tenant_url_mapping)


class TestResolveAndBuildPaths:
    """Test suite for `resolve_and_build_paths` utility."""

    def test_resolve_and_build_paths_2_tuple(self):
        """Test 2-tuple entry (file_path, api_path) builds expected resolver."""
        mapping = [("core.apps.users.urls", "users")]
        resolvers = resolve_and_build_paths(mapping)

        assert len(resolvers) == 1
        assert isinstance(resolvers[0], URLResolver)
        assert str(resolvers[0].pattern) == "users/"

    def test_resolve_and_build_paths_slash_normalization(self):
        """Test normalization of leading and trailing slashes in api_path."""
        mapping = [("core.apps.users.urls", "/users/")]
        resolvers = resolve_and_build_paths(mapping)

        assert str(resolvers[0].pattern) == "users/"

    def test_resolve_and_build_paths_empty_api_path(self):
        """Test empty api_path produces an empty route string."""
        mapping = [("core.apps.users.urls", "")]
        resolvers = resolve_and_build_paths(mapping)

        assert str(resolvers[0].pattern) == ""

    def test_resolve_and_build_paths_invalid_tuple_raises_value_error(self):
        """Test that non-2-tuple entries raise ValueError."""
        with pytest.raises(ValueError, match="Invalid URL mapping entry, got:"):
            resolve_and_build_paths([("invalid_single_entry",)])

        with pytest.raises(ValueError, match="Invalid URL mapping entry, got:"):
            resolve_and_build_paths([("a", "b", "c")])

    def test_resolve_and_build_paths_multiple_entries(self):
        """Test building paths for multiple mappings."""
        mapping = [
            ("core.apps.users.urls", "users"),
            ("core.apps.crm.urls", "customers"),
        ]
        resolvers = resolve_and_build_paths(mapping)

        assert len(resolvers) == 2
        patterns = [str(r.pattern) for r in resolvers]
        assert "users/" in patterns
        assert "customers/" in patterns


class TestCoreAPIURLConfiguration:
    """Test suite for core API URL wiring and reverse lookup."""

    def test_core_url_mapping_and_patterns_defined(self):
        """Verify core_tenant_url_mapping contains expected registered apps."""
        registered_apps = [entry[0] for entry in core_tenant_url_mapping]
        assert "core.apps.users.urls" in registered_apps
        assert "core.apps.crm.urls" in registered_apps

        patterns = [str(r.pattern) for r in core_api_url_patterns]
        assert "users/" in patterns
        assert "customers/" in patterns

    def test_reverse_known_endpoint(self):
        """Verify known endpoint can be reversed through core URL patterns."""
        reversed_url = reverse("social-google-login")
        assert reversed_url == "/api/users/v1/auth/social/google/"

    def test_resolve_known_endpoint(self):
        """Verify known URL path resolves to expected view name."""
        match = resolve("/api/users/v1/auth/social/google/")
        assert match.url_name == "social-google-login"

    def test_urls_and_public_urls_importable(self):
        """Verify root urlconfs can be imported without error."""
        assert len(core.config.urls.urls.urlpatterns) > 0
        assert len(core.config.urls.public_urls.urlpatterns) > 0

    def test_docs_urls_reversed_on_tenant_and_public(self):
        """Verify schema, swagger-ui, and redoc reverse on both tenant and public urlconfs."""
        assert reverse("schema", urlconf="core.config.urls.urls") == "/schema/"
        assert (
            reverse("swagger-ui", urlconf="core.config.urls.urls")
            == "/schema/swagger-ui/"
        )
        assert reverse("redoc", urlconf="core.config.urls.urls") == "/schema/redoc/"

        assert reverse("schema", urlconf="core.config.urls.public_urls") == "/schema/"
        assert (
            reverse("swagger-ui", urlconf="core.config.urls.public_urls")
            == "/schema/swagger-ui/"
        )
        assert (
            reverse("redoc", urlconf="core.config.urls.public_urls") == "/schema/redoc/"
        )

    def test_sample_project_api_urlconfs_importable(self):
        """Verify sample_project API and protected URLconfs expose urlpatterns."""
        assert len(sample_project.config.api_urls.urlpatterns) > 0
        assert len(sample_project.config.api_protected.urlpatterns) > 0

    def test_resolve_root_view_cbv_string_and_callable(self):
        """Verify resolve_root_view resolves dotted CBV paths and plain callables."""
        cbv_view = resolve_root_view("core.apps.users.api.template_views.LoginView")
        assert callable(cbv_view)

        def dummy_view(request):
            return None

        assert resolve_root_view(dummy_view) is dummy_view

    def test_enable_project_templates_false_omits_template_urls(self, settings):
        """Verify template URLs are omitted when ENABLE_PROJECT_TEMPLATES is False."""
        settings.ENABLE_PROJECT_TEMPLATES = False
        try:
            reloaded = importlib.reload(core.config.urls.urls)
            url_names = [getattr(p, "name", None) for p in reloaded.urlpatterns]
            assert "ui-root" in url_names
            assert "ui-login" not in url_names
        finally:
            settings.ENABLE_PROJECT_TEMPLATES = True
            importlib.reload(core.config.urls.urls)


class TestRouterUtilities:
    """Test suite for top-level and nested router instance factories."""

    def test_get_api_router_instance_environment_awareness(self, settings):
        """get_api_router_instance returns DefaultRouter in DEBUG and SimpleRouter in production."""
        settings.DEBUG = True
        router_debug = get_api_router_instance()
        assert isinstance(router_debug, DefaultRouter)

        settings.DEBUG = False
        router_prod = get_api_router_instance()
        assert isinstance(router_prod, SimpleRouter)
        assert not isinstance(router_prod, DefaultRouter)

    def test_get_nested_api_router_instance_environment_awareness(self, settings):
        """get_nested_api_router_instance returns NestedDefaultRouter in DEBUG and NestedSimpleRouter in production."""

        class DummyViewSet(viewsets.GenericViewSet):
            pass

        parent_router = SimpleRouter()
        parent_router.register(r"parents", DummyViewSet, basename="parent")

        settings.DEBUG = True
        nested_debug = get_nested_api_router_instance(
            parent_router, r"parents", lookup="parent"
        )
        assert isinstance(nested_debug, NestedDefaultRouter)

        settings.DEBUG = False
        nested_prod = get_nested_api_router_instance(
            parent_router, r"parents", lookup="parent"
        )
        assert isinstance(nested_prod, NestedSimpleRouter)
        assert not isinstance(nested_prod, NestedDefaultRouter)
