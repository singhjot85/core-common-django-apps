"""
Unit tests for AppResolver, bundle expansion, overrides, and topological sorting.
"""

import pytest

from core.libraries.app_resolver import (
    AppBundleNotFoundError,
    AppDependencyCycleError,
    AppResolver,
    AppResolverError,
    AppResolverResult,
    resolve_app_list,
    resolve_apps,
)


class TestAppResolverUnits:
    """Unit tests for individual resolution features."""

    def test_direct_and_external_apps(self):
        """Direct app names and external dependencies are added directly."""
        apps = ["core.apps.users", "rest_framework", "django_tenants"]
        resolved = resolve_app_list(apps)
        assert "core.apps.users" in resolved
        assert "rest_framework" in resolved
        assert "django_tenants" in resolved

    def test_bundle_expansion(self):
        """$bundle_<name> expands into its constituent apps."""
        apps = ["$bundle_core_base"]
        resolved = resolve_app_list(apps)
        assert resolved == [
            "core.apps.tenants",
            "core.libraries.swappable_settings",
            "core.apps.users",
        ]

    def test_custom_bundle_expansion(self):
        """Custom bundles defined in constructor expand properly."""
        resolver = AppResolver(
            bundles={"$bundle_custom": ["app_a", "app_b"]},
        )
        resolved = resolver.resolve_list(["$bundle_custom", "app_c"])
        assert resolved == ["app_a", "app_b", "app_c"]

    def test_bundle_deduplication_preserves_existing(self):
        """If an app from a bundle is already in the list, existing position is kept."""
        apps = ["core.apps.users", "$bundle_core_base"]
        resolved = resolve_app_list(apps)
        # Because users depends on configurations and tenants, topological sort places prerequisites first
        assert resolved == [
            "core.apps.tenants",
            "core.libraries.swappable_settings",
            "core.apps.users",
        ]
        assert resolved.count("core.apps.users") == 1

    def test_unknown_bundle_raises_error(self):
        """Unrecognized bundle spec raises AppBundleNotFoundError."""
        with pytest.raises(AppBundleNotFoundError, match="Unknown app bundle"):
            resolve_app_list(["$bundle_nonexistent"])

    def test_circular_bundle_reference_raises_error(self):
        """Circular bundle expansion raises AppDependencyCycleError."""
        resolver = AppResolver(
            bundles={
                "$bundle_a": ["$bundle_b"],
                "$bundle_b": ["$bundle_a"],
            }
        )
        with pytest.raises(AppDependencyCycleError, match="Circular bundle reference"):
            resolver.resolve_list(["$bundle_a"])

    def test_override_tuple_replaces_core_app(self):
        """Override tuple replaces matching core app in place."""
        apps = [
            "core.apps.tenants",
            "core.libraries.swappable_settings",
            ("users", "custom.apps.users"),
            "core.apps.users",
        ]
        resolved = resolve_app_list(apps)
        assert "custom.apps.users" in resolved
        assert "core.apps.users" not in resolved

    def test_override_tuple_exact_path_match(self):
        """Override tuple matching exact full path replaces the app."""
        apps = [
            "core.apps.tenants",
            ("core.apps.users", "my_project.users"),
            "core.apps.users",
        ]
        resolved = resolve_app_list(apps)
        assert "my_project.users" in resolved
        assert "core.apps.users" not in resolved

    def test_override_tuple_appends_when_target_not_present(self):
        """Override tuple appends replacement when target was not in list."""
        apps = ["core.apps.tenants", ("crm", "my_project.crm")]
        resolved = resolve_app_list(apps)
        assert "my_project.crm" in resolved

    def test_override_tuple_invalid_length_raises(self):
        """Override tuple with length != 2 raises AppResolverError."""
        with pytest.raises(AppResolverError, match="must have length 2"):
            resolve_app_list([("only_one_item",)])

    def test_invalid_spec_type_raises(self):
        """Non-string, non-tuple specification raises AppResolverError."""
        with pytest.raises(AppResolverError, match="Invalid app specification type"):
            resolve_app_list([12345])

    def test_override_map_global_replacement(self):
        """Global override_map replaces matching apps across list."""
        resolved = resolve_app_list(
            ["core.apps.tenants", "core.apps.users"],
            override_map={"users": "host.users"},
        )
        assert "host.users" in resolved
        assert "core.apps.users" not in resolved

    def test_override_map_remaps_dependencies(self):
        """Overridden apps inherit dependencies and satisfy dependents."""
        # core.apps.crm depends on users; when users is overridden to host.users,
        # host.users must still appear BEFORE crm!
        resolved = resolve_app_list(
            ["core.apps.crm", "core.apps.tenants", "core.apps.users"],
            override_map={"users": "host.users"},
        )
        assert resolved.index("host.users") < resolved.index("core.apps.crm")

    def test_topological_sort_preserves_relative_order_when_unrelated(self):
        """Apps without dependency relationships retain their relative definition order."""
        apps = ["app_gamma", "app_alpha", "app_beta"]
        resolved = resolve_app_list(apps, dependencies={})
        assert resolved == ["app_gamma", "app_alpha", "app_beta"]

    def test_topological_sort_reorders_dependents(self):
        """Prerequisites are sorted ahead of dependents."""
        apps = [
            "core.apps.invoices",
            "core.apps.tenants",
            "core.libraries.swappable_settings",
        ]
        resolved = resolve_app_list(apps)
        assert resolved.index("core.apps.tenants") < resolved.index(
            "core.libraries.swappable_settings"
        )
        assert resolved.index("core.libraries.swappable_settings") < resolved.index(
            "core.apps.invoices"
        )

    def test_dependency_cycle_raises_error(self):
        """Circular dependency graph raises AppDependencyCycleError."""
        resolver = AppResolver(
            dependencies={
                "app_x": ["app_y"],
                "app_y": ["app_x"],
            }
        )
        with pytest.raises(
            AppDependencyCycleError, match="Circular dependency detected"
        ):
            resolver.resolve_list(["app_x", "app_y"])


class TestMultiTenantAppResolution:
    """Tests for resolve_apps() handling INSTALLED_APPS, SHARED_APPS, and TENANT_APPS."""

    def test_resolve_apps_result_structure_and_unpacking(self):
        """resolve_apps returns AppResolverResult and unpacks cleanly as 3-tuple."""
        result = resolve_apps(
            project_apps=["core.apps.tenants", "core.apps.users"],
            public_apps=["django_tenants", "core.apps.tenants"],
            tenant_apps=["core.apps.users"],
        )
        assert isinstance(result, AppResolverResult)
        assert "core.apps.tenants" in result.shared_apps
        assert "core.apps.users" in result.tenant_apps
        assert "django_tenants" in result.installed_apps

        # Unpack as 3-tuple
        installed, shared, tenant = result
        assert installed == result.installed_apps
        assert shared == result.shared_apps
        assert tenant == result.tenant_apps

    def test_resolve_apps_with_bundle_and_override_tuple(self):
        """resolve_apps correctly handles bundles and override tuples in project_apps."""
        result = resolve_apps(
            project_apps=[
                "$bundle_crm",
                ("users", "custom.users"),
            ],
            public_apps=["core.apps.tenants", "core.apps.users"],
            tenant_apps=["core.apps.crm", "core.apps.users"],
        )
        # Verify custom.users replaced core.apps.users in both shared and tenant lists
        assert "custom.users" in result.shared_apps
        assert "core.apps.users" not in result.shared_apps

        assert "custom.users" in result.tenant_apps
        assert "core.apps.users" not in result.tenant_apps

        # Verify CRM and configurations were unpacked from $bundle_crm
        assert "core.libraries.swappable_settings" in result.installed_apps
        assert "core.apps.crm" in result.installed_apps
