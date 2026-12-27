"""
Tests for the seeder fixture management admin view (discovery and loading).
"""

from __future__ import annotations

import json
import pathlib

import pytest
from django.test import Client, override_settings
from django.urls import reverse

from core.apps.crm import get_customer_preference_type_model
from core.apps.users.factories import UserFactory
from core.libraries.seeder.views import (
    discover_development_files,
    discover_fixture_files,
)
from core.tests.conftest import (
    _provision_tenant,
    other_tenant_host,
    other_tenant_schema_name,
    tenant_host,
    tenant_schema_name,
)
from core.utils.database import core_schema_context

CustomerPreferenceType = get_customer_preference_type_model()


@pytest.fixture(scope="session")
def fixture_test_tenants(django_db_setup, django_db_blocker):
    """
    Reuse the shared test and secondary tenant schemas once per session.

    Avoids running full schema migrations per test inside fixture-view tests.
    """
    with django_db_blocker.unblock():
        primary = _provision_tenant(tenant_schema_name, tenant_host)
        secondary = _provision_tenant(other_tenant_schema_name, other_tenant_host)
        return primary, secondary


@pytest.fixture
def admin_client(settings):
    """
    Exercise admin URLs without tenant-domain routing in library tests.
    """
    middleware = [
        name
        for name in settings.MIDDLEWARE
        if name != "django_tenants.middleware.main.TenantMainMiddleware"
    ]
    with override_settings(MIDDLEWARE=middleware):
        yield Client()


@pytest.mark.django_db
class TestFixtureManagementDiscovery:
    def test_discovers_core_app_fixtures(self):
        """
        Discovers production fixture JSON files from installed core apps.
        """
        entries = discover_fixture_files()
        keys = {entry["key"]: entry for entry in entries}

        assert "customer_preference_type/dark_mode.json" in keys
        entry = keys["customer_preference_type/dark_mode.json"]
        assert entry["display_name"] == "Dark Mode"
        sources = entry["sources"]
        assert any(src["origin"] == "core" for src in sources)

    def test_discovers_overridden_app_fixtures_from_app_override_map(
        self, tmp_path, settings, monkeypatch
    ):
        """
        Includes fixture files from overridden core apps in ``APP_OVERRIDE_MAP``.
        """
        overridden_pkg = tmp_path / "overridden_core_app"
        core_fixture = (
            overridden_pkg / "fixtures" / "customer_preference_type" / "dark_mode.json"
        )
        core_fixture.parent.mkdir(parents=True)
        core_fixture.write_text('{"code": "dark_mode"}', encoding="utf-8")

        monkeypatch.setattr(
            "core.libraries.seeder.loaders.static.FileBasedFixtureLoader._resolve_package_dir",
            staticmethod(
                lambda target: overridden_pkg if target == "fake_core_app" else None
            ),
        )

        with override_settings(APP_OVERRIDE_MAP={"fake_core_app": "apps.host_app"}):
            entries = discover_fixture_files()

        keys = {entry["key"]: entry for entry in entries}
        sources = keys["customer_preference_type/dark_mode.json"]["sources"]
        assert any(src["path"] == core_fixture.resolve() for src in sources)

    def test_discovers_development_files_from_dev_setup_dir(self, tmp_path):
        """
        Discovers development seed JSON files under ``settings.DEV_SETUP_DIR``.
        """
        dev_file = tmp_path / "dev_users" / "users.json"
        dev_file.parent.mkdir(parents=True)
        dev_file.write_text('[{"username": "alice"}]', encoding="utf-8")

        with override_settings(DEV_SETUP_DIR=str(tmp_path)):
            entries = discover_development_files()

        keys = {entry["key"]: entry for entry in entries}
        assert "dev_users/users.json" in keys
        source = keys["dev_users/users.json"]["sources"][0]
        assert source["origin"] == "host-repo"
        assert source["label"].startswith("host-repo/")


@pytest.mark.django_db
class TestFixtureManagementView:
    def test_debug_true_shows_both_sections(self, admin_client):
        """
        Render both Production Fixtures and Development Data when DEBUG is True.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        with override_settings(DEBUG=True):
            response = admin_client.get(reverse("private_admin:fixture_management"))

        assert response.status_code == 200
        assert b"Production Fixtures" in response.content
        assert b"Development Data" in response.content

    def test_debug_false_hides_development_section(self, admin_client):
        """
        Hide Development Data section when DEBUG is False.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        with override_settings(DEBUG=False):
            response = admin_client.get(reverse("private_admin:fixture_management"))

        assert response.status_code == 200
        assert b"Production Fixtures" in response.content
        assert b"Development Data" not in response.content

    def test_post_rejects_non_superuser(self, admin_client):
        """
        Reject POST load requests from non-superuser staff with 403.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=False))
        response = admin_client.post(
            reverse("private_admin:fixture_management"),
            data=json.dumps({"items": []}),
            content_type="application/json",
        )
        assert response.status_code == 403

    def test_post_rejects_development_when_debug_false(self, admin_client):
        """
        Block development data loading when DEBUG is False.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        with override_settings(DEBUG=False):
            response = admin_client.post(
                reverse("private_admin:fixture_management"),
                data=json.dumps(
                    {
                        "items": [
                            {
                                "category": "development",
                                "key": "dev_users/users.json",
                                "source": "host-repo:users.json",
                            }
                        ]
                    }
                ),
                content_type="application/json",
            )
        assert response.status_code == 403

    def test_post_rejects_unknown_source_path(self, admin_client):
        """
        Reject arbitrary or unknown source identifiers not in the discovered catalog.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        response = admin_client.post(
            reverse("private_admin:fixture_management"),
            data=json.dumps(
                {
                    "items": [
                        {
                            "category": "fixture",
                            "key": "customer_preference_type/dark_mode.json",
                            "source": "core:../../etc/passwd",
                        }
                    ]
                }
            ),
            content_type="application/json",
        )
        assert response.status_code == 400
        assert response.json()["status"] == "error"

    def test_post_loads_selected_production_fixture(
        self, admin_client, fixture_test_tenants
    ):
        """
        Load a selected production fixture from its chosen source into the database.
        """
        tenant_a, tenant_b = fixture_test_tenants
        entries = {e["key"]: e for e in discover_fixture_files()}
        dark_mode = entries["customer_preference_type/dark_mode.json"]
        source_id = dark_mode["sources"][0]["id"]

        with core_schema_context(tenant_b.schema_name):
            CustomerPreferenceType.objects.filter(code="dark_mode").delete()

        with core_schema_context(tenant_a.schema_name):
            admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
            CustomerPreferenceType.objects.filter(code="dark_mode").delete()
            response = admin_client.post(
                reverse("private_admin:fixture_management"),
                data=json.dumps(
                    {
                        "items": [
                            {
                                "category": "fixture",
                                "key": "customer_preference_type/dark_mode.json",
                                "source": source_id,
                            }
                        ]
                    }
                ),
                content_type="application/json",
            )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert len(payload["loaded"]) == 1

        with core_schema_context(tenant_a.schema_name):
            assert CustomerPreferenceType.objects.filter(code="dark_mode").exists()

        with core_schema_context(tenant_b.schema_name):
            assert not CustomerPreferenceType.objects.filter(code="dark_mode").exists()

    def test_post_loads_host_override_source_when_selected(
        self, admin_client, fixture_test_tenants, tmp_path, monkeypatch
    ):
        """
        Loading a host-repo source uses that file instead of the core file.
        """
        tenant, _ = fixture_test_tenants
        host_pkg = tmp_path / "host_crm"
        host_fixture = (
            host_pkg / "fixtures" / "customer_preference_type" / "dark_mode.json"
        )
        host_fixture.parent.mkdir(parents=True)
        host_fixture.write_text(
            json.dumps(
                {
                    "code": "dark_mode",
                    "label": "Host Override Dark Mode",
                    "data_type": "bool",
                    "default_value": True,
                    "values": [True, False],
                }
            ),
            encoding="utf-8",
        )

        fake_app_cfg = type("FakeAppConfig", (), {"path": str(host_pkg)})()
        real_get_app_configs = __import__(
            "django.apps", fromlist=["apps"]
        ).apps.get_app_configs
        monkeypatch.setattr(
            "core.libraries.seeder.views.apps.get_app_configs",
            lambda: [*real_get_app_configs(), fake_app_cfg],
        )

        entries = {e["key"]: e for e in discover_fixture_files()}
        sources = entries["customer_preference_type/dark_mode.json"]["sources"]
        host_source = next(
            src
            for src in sources
            if src["path"] == pathlib.Path(host_fixture).resolve()
        )

        with core_schema_context(tenant.schema_name):
            CustomerPreferenceType.objects.update_or_create(
                code="dark_mode",
                defaults={
                    "label": "Old Core Label",
                    "data_type": "bool",
                    "default_value": False,
                    "values": [],
                },
            )
            admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
            response = admin_client.post(
                reverse("private_admin:fixture_management"),
                data=json.dumps(
                    {
                        "items": [
                            {
                                "category": "fixture",
                                "key": "customer_preference_type/dark_mode.json",
                                "source": host_source["id"],
                            }
                        ]
                    }
                ),
                content_type="application/json",
            )

        assert response.status_code == 200
        with core_schema_context(tenant.schema_name):
            pref = CustomerPreferenceType.objects.get(code="dark_mode")
            assert pref.label == "Host Override Dark Mode"
