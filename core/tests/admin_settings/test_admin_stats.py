"""Exercise count stats, cache isolation, ordering, and refresh access."""

import pytest
from django.contrib.auth import get_user_model
from django.core.cache.backends.locmem import LocMemCache
from django.db import models
from django.test import Client, override_settings
from django.urls import reverse
from django_tenants.utils import schema_context

from core.apps.tenants.factories import TenantFactory
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings import admin_stats
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site

User = get_user_model()


def test_stat_registry_requires_scope():
    """
    Reject a concrete stat with no public or tenant site scope.
    """

    class UserCountBuilder(admin_stats.BaseStatsQueryBuilder):
        model = User
        manager = "objects"

        def get_query(self):
            return models.Q()

    with pytest.raises(ValueError, match="at least one site scope"):

        class UnscopedStat(admin_stats.BaseAdminStats):
            key = "tests.unscoped"
            label = "Users"
            output_type = admin_stats.StatOutputType.COUNT
            admin_order = 1
            builder = UserCountBuilder

            def has_permission(self):
                return True


def test_stat_registry_separates_public_and_tenant_sites(rf, stat_provider):
    """
    Keep a tenant-only stat off the public dashboard by default.
    """
    stat_class, _ = stat_provider

    assert stat_class.key in private_admin_site.get_admin_stat_keys(rf.get("/admin/"))
    assert stat_class.key not in public_admin_site.get_admin_stat_keys(
        rf.get("/admin/")
    )


@pytest.fixture
def stat_provider(monkeypatch):
    """Register a count provider and isolate its cache for one test."""

    class UserCountBuilder(admin_stats.BaseStatsQueryBuilder):
        """Count test-scoped users through the swappable user manager."""

        model = User
        manager = "objects"

        def get_query(self):
            """Restrict the count to users created for these stat tests."""
            return models.Q(email__startswith="stat-count-")

    class UserCountStat(admin_stats.BaseAdminStats):
        """Show the count only to superusers on a selected site."""

        key = "tests.user_count"
        label = "Users"
        output_type = admin_stats.StatOutputType.COUNT
        admin_order = 2
        builder = UserCountBuilder
        is_tenant_scoped = True

        def has_permission(self):
            """Limit the stat to superusers."""
            return self.stat_input.request.user.is_superuser

    monkeypatch.setattr(
        private_admin_site,
        "get_admin_stat_keys",
        lambda request: (UserCountStat.key,),
    )
    monkeypatch.setattr(admin_stats.executor, "cache", LocMemCache("stats-test", {}))
    yield UserCountStat, UserCountBuilder
    admin_stats.admin_stat_tenant_registry.unregister(UserCountStat.key)


def stat_input(rf, user):
    """Build the request contract used by a provider."""
    request = rf.get("/admin/")
    request.user = user
    request.tenant = TenantFactory.build()
    return admin_stats.AdminStatsInput(request, private_admin_site)


@pytest.mark.django_db
class TestAdminStats:
    def test_dashboard_places_count_above_columns(self, rf, stat_provider):
        """Render the selected COUNT card directly below the page heading."""
        user = UserFactory(is_staff=True, is_superuser=True)
        UserFactory(email="stat-count-one@example.com", is_staff=False)
        request = stat_input(rf, user).request

        response = private_admin_site.index(request).render()

        assert response.context_data["dashboard_stats"][0].data == {"count": 1}
        assert response.content.index(
            b'class="core-dashboard-stats"'
        ) < response.content.index(b'class="core-dashboard-layout"')
        assert b"Quick stats" in response.content
        assert b"/refresh/" in response.content

    def test_zero_count_is_cached(self, rf, stat_provider, monkeypatch):
        """Reuse a zero count without rerunning its builder."""
        stat_class, builder = stat_provider
        user = UserFactory(is_staff=True, is_superuser=True)
        stat = stat_class(stat_input(rf, user))
        calls = []
        original = builder.execute_query

        def counted_query(self):
            """Record each actual aggregate evaluation."""
            calls.append(True)
            return original(self)

        monkeypatch.setattr(builder, "execute_query", counted_query)

        first = stat.get_response()
        second = stat.get_response()

        assert first.data == second.data == {"count": 0}
        assert first.computed_at == second.computed_at
        assert len(calls) == 1

    def test_cache_key_separates_schema_and_user(self, rf, stat_provider):
        """Keep cached stats separate across tenant schemas and users."""
        stat_class, _ = stat_provider
        first = stat_class(stat_input(rf, UserFactory.build(pk=11)))
        second = stat_class(stat_input(rf, UserFactory.build(pk=12)))

        with schema_context("tenant_one"):
            tenant_key = first.get_cache_key()
            admin_stats.executor.cache.set(tenant_key, {"data": {"count": 1}})
        with schema_context("tenant_two"):
            other_tenant_key = first.get_cache_key()
            other_user_key = second.get_cache_key()
            assert first.fetch_from_cache() is None

        assert len({tenant_key, other_tenant_key, other_user_key}) == 3

    def test_duplicate_order_fails_before_counting(
        self, rf, stat_provider, monkeypatch
    ):
        """Reject a layout clash before any provider evaluates its query."""
        first, builder = stat_provider

        class DuplicateOrderStat(first):
            """Use a different key but the same dashboard position."""

            key = "tests.duplicate_order"

        monkeypatch.setattr(
            private_admin_site,
            "get_admin_stat_keys",
            lambda request: (first.key, DuplicateOrderStat.key),
        )
        request = stat_input(rf, UserFactory(is_staff=True, is_superuser=True)).request

        try:
            with pytest.raises(ValueError, match="share order 2"):
                private_admin_site.index(request)
        finally:
            admin_stats.admin_stat_tenant_registry.unregister(DuplicateOrderStat.key)

    def test_refresh_recomputes_cached_stat(self, settings, stat_provider):
        """Refresh one count and show the new value on the dashboard."""
        stat_class, _ = stat_provider
        middleware = [
            name
            for name in settings.MIDDLEWARE
            if name != "django_tenants.middleware.main.TenantMainMiddleware"
        ]
        with override_settings(MIDDLEWARE=middleware):
            client = Client()
            user = UserFactory(is_staff=True, is_superuser=True)
            client.force_login(user)
            url = reverse("private_admin:admin_stat_refresh", args=[stat_class.key])
            before = client.get(reverse("private_admin:index"))
            UserFactory(email="stat-count-one@example.com", is_staff=False)
            refreshed = client.post(url)
            after = client.get(reverse("private_admin:index"))

        assert before.context_data["dashboard_stats"][0].data == {"count": 0}
        assert refreshed.status_code == 302
        assert after.context_data["dashboard_stats"][0].data == {"count": 1}

    def test_failed_refresh_keeps_previous_cached_value(
        self, rf, stat_provider, monkeypatch
    ):
        """Leave a successful count cached when a later recomputation fails."""
        stat_class, builder = stat_provider
        stat = stat_class(stat_input(rf, UserFactory(is_staff=True, is_superuser=True)))
        original = stat.get_response()

        def failed_query(self):
            """Represent a database failure during refresh."""
            raise RuntimeError("count unavailable")

        monkeypatch.setattr(builder, "execute_query", failed_query)

        with pytest.raises(RuntimeError, match="count unavailable"):
            stat.get_response(refresh=True)
        assert stat.get_response() == original

    def test_refresh_checks_site_permission_and_csrf(
        self, settings, stat_provider, monkeypatch
    ):
        """Block unselected, unauthorized, and tokenless refresh requests."""
        stat_class, _ = stat_provider
        middleware = [
            name
            for name in settings.MIDDLEWARE
            if name != "django_tenants.middleware.main.TenantMainMiddleware"
        ]
        with override_settings(MIDDLEWARE=middleware):
            client = Client()
            client.force_login(UserFactory(is_staff=True, is_superuser=False))
            url = reverse("private_admin:admin_stat_refresh", args=[stat_class.key])
            denied = client.post(url)

            monkeypatch.setattr(
                private_admin_site, "get_admin_stat_keys", lambda request: ()
            )
            missing = client.post(url)
            monkeypatch.setattr(
                private_admin_site,
                "get_admin_stat_keys",
                lambda request: (stat_class.key,),
            )

            csrf_client = Client(enforce_csrf_checks=True)
            csrf_client.force_login(UserFactory(is_staff=True, is_superuser=True))
            tokenless = csrf_client.post(url)

        assert denied.status_code == 403
        assert missing.status_code == 404
        assert tokenless.status_code == 403
