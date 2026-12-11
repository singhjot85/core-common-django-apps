import json
import pathlib
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.conf import settings

from core.apps.crm.fixtures.seeder import CustomerPreferenceTypeSeeder
from core.apps.tenants.fixtures.seeder import (
    ConfigurationSeeder,
    PublicConfigurationSeeder,
)
from core.apps.tenants.tasks import provision_tenant_schema
from core.libraries.seeder import FileBasedLoader
from core.libraries.seeder.runner import SeederRunner
from core.libraries.swappable_settings import get_configuration_model

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
CORE_BASE_DIR = REPO_ROOT / "core"
APPS_DIR = CORE_BASE_DIR / "apps"


class TestFixtureJSONFiles:
    """Validate that all production fixture JSON files exist and are valid JSON."""

    FIXTURE_PATHS = [
        APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / "language.json",
        APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / "newsletter.json",
        APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / "dark_mode.json",
        APPS_DIR / "users" / "fixtures" / "configuration" / "users_template_label.json",
        APPS_DIR / "crm" / "fixtures" / "configuration" / "crm_configuration.json",
    ]

    @pytest.mark.parametrize("fixture_path", FIXTURE_PATHS, ids=lambda p: p.name)
    def test_fixture_json_exists(self, fixture_path):
        """Each fixture JSON file must exist."""
        assert fixture_path.exists(), f"Missing fixture: {fixture_path}"

    @pytest.mark.parametrize("fixture_path", FIXTURE_PATHS, ids=lambda p: p.name)
    def test_fixture_json_is_valid(self, fixture_path):
        """Each fixture JSON file must be parseable and contain a list or non-empty dict."""
        if not fixture_path.exists():
            pytest.skip(f"File missing: {fixture_path}")

        data = json.loads(fixture_path.read_text())
        assert isinstance(data, (list, dict)), (
            f"{fixture_path.name} should contain a JSON array or object"
        )
        assert len(data) > 0, f"{fixture_path.name} should not be empty"

    @pytest.mark.parametrize(
        "filename", ["language.json", "newsletter.json", "dark_mode.json"]
    )
    def test_preference_types_have_required_fields(self, filename):
        """CustomerPreferenceType fixture entries must have code, label, data_type."""
        path = APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / filename
        data = json.loads(path.read_text())
        assert "code" in data, f"Missing 'code' in {data}"
        assert "label" in data, f"Missing 'label' in {data}"
        assert "data_type" in data, f"Missing 'data_type' in {data}"

    @pytest.mark.parametrize(
        "path",
        [
            APPS_DIR
            / "users"
            / "fixtures"
            / "configuration"
            / "users_template_label.json",
            APPS_DIR / "crm" / "fixtures" / "configuration" / "crm_configuration.json",
        ],
        ids=lambda p: p.name,
    )
    def test_configuration_entries_have_required_fields(self, path):
        """Configuration fixture entries must have name, interface_type, details."""
        data = json.loads(path.read_text())
        entries = data if isinstance(data, list) else [data]
        for entry in entries:
            assert "name" in entry
            assert "interface_type" in entry
            assert "details" in entry


class TestFixtureSeedersSchemaConfiguration:
    """Validate that production fixture seeder classes have correct metadata."""

    def test_customer_preference_type_seeder_is_organization_tenant_type(self):
        """CustomerPreferenceTypeSeeder is configured for organization tenant type."""
        assert CustomerPreferenceTypeSeeder.is_fixture is True
        assert (
            CustomerPreferenceTypeSeeder.tenant_type
            == settings.TENANT_TYPE_ORGANIZATION
        )

    def test_configuration_seeder_metadata(self):
        """ConfigurationSeeder targets organization schemas and PublicConfigurationSeeder targets public."""
        assert ConfigurationSeeder.is_fixture is True
        assert ConfigurationSeeder.tenant_type == settings.TENANT_TYPE_ORGANIZATION
        assert ConfigurationSeeder.loader.dir_name == "configuration"

        assert PublicConfigurationSeeder.is_fixture is True
        assert PublicConfigurationSeeder.tenant_type == settings.TENANT_TYPE_PUBLIC
        assert PublicConfigurationSeeder.loader.dir_name == "public_configuration"

    @pytest.mark.django_db
    def test_configuration_seeder_seeds_once_and_preserves_existing(self):
        """ConfigurationSeeder seeds crm_configuration and users_template_label without overwriting edits."""
        Configuration = get_configuration_model()

        ConfigurationSeeder().run()

        crm_cfg = Configuration.objects.get(interface_type="crm_configuration")
        assert crm_cfg.details["max_document_upload_size"] == 10485760
        assert crm_cfg.details["ocr_native_text_min_chars"] == 50
        assert Configuration.objects.filter(
            interface_type="users_template_label"
        ).exists()

        # Modify existing config and re-run seeder; existing value must remain untouched.
        crm_cfg.details["ocr_native_text_min_chars"] = 99
        crm_cfg.save(update_fields=["details"])

        ConfigurationSeeder().run()

        crm_cfg.refresh_from_db()
        assert crm_cfg.details["ocr_native_text_min_chars"] == 99

    def test_fixture_loader_app_override_map_host_wins_fallback(
        self, tmp_path, settings
    ):
        """FileBasedFixtureLoader falls back to overridden core app fixtures when not overridden by host."""
        host_pkg = tmp_path / "host_users"
        core_pkg = tmp_path / "core_users"
        (host_pkg / "fixtures" / "configuration").mkdir(parents=True)
        (core_pkg / "fixtures" / "configuration").mkdir(parents=True)

        (
            host_pkg / "fixtures" / "configuration" / "users_template_label.json"
        ).write_text(
            '{"name": "Host Labels", "interface_type": "users_template_label", "details": {"source": "host"}}'
        )
        (
            core_pkg / "fixtures" / "configuration" / "users_template_label.json"
        ).write_text(
            '{"name": "Core Labels", "interface_type": "users_template_label", "details": {"source": "core"}}'
        )
        (core_pkg / "fixtures" / "configuration" / "extra_core_cfg.json").write_text(
            '{"name": "Extra Core", "interface_type": "extra_core_cfg", "details": {"source": "core"}}'
        )

        class _FakeHostApp:
            name = "apps.users"
            path = str(host_pkg)

        settings.APP_OVERRIDE_MAP = {"users": "apps.users"}
        loader = FileBasedLoader(
            dir_name="configuration",
            load_method=FileBasedLoader.LOAD_INDIVIDUAL,
            is_fixture=True,
        )

        # Verify app-label override resolves to core.apps.users via _resolve_package_dir
        resolved_users_dir = loader._resolve_package_dir("users")
        assert resolved_users_dir is not None
        assert resolved_users_dir.name == "users"

        with (
            patch("django.apps.apps.get_app_configs", return_value=[_FakeHostApp()]),
            patch.object(loader, "_resolve_package_dir", return_value=core_pkg),
        ):
            data = loader.get_data()

        by_type = {item["interface_type"]: item for item in data}
        assert set(by_type.keys()) == {"users_template_label", "extra_core_cfg"}
        assert by_type["users_template_label"]["details"]["source"] == "host"
        assert by_type["extra_core_cfg"]["details"]["source"] == "core"

    @pytest.mark.django_db
    def test_runner_target_schemas_filters_execution(self):
        """SeederRunner.run(target_schemas=[...]) only executes seeders matching those schemas."""

        class _DummyPublicSeeder:
            seeder_label = "dummy_public"
            tenant_type = settings.TENANT_TYPE_PUBLIC
            run_calls = 0

            def run(self):
                type(self).run_calls += 1
                return []

        class _DummyTenantSeeder:
            seeder_label = "dummy_tenant"
            tenant_type = settings.TENANT_TYPE_ORGANIZATION
            run_calls = 0

            def run(self):
                type(self).run_calls += 1
                return []

        runner = SeederRunner(
            seeder_registry={
                "dummy_public": _DummyPublicSeeder,
                "dummy_tenant": _DummyTenantSeeder,
            }
        )
        with (
            patch.object(
                runner,
                "topo_sorted_instances",
                return_value=[_DummyPublicSeeder, _DummyTenantSeeder],
            ),
            patch.object(runner, "get_tenant_schemas", return_value=["acme", "br"]),
            patch("core.libraries.seeder.runner.core_schema_context") as mock_ctx,
            patch("core.libraries.seeder.runner.is_multi_tenant", return_value=True),
        ):
            runner.run(target_schemas=["acme"])

        assert _DummyPublicSeeder.run_calls == 0
        assert _DummyTenantSeeder.run_calls == 1
        mock_ctx.assert_called_once_with("acme")

    def test_provision_tenant_schema_respects_seed_fixtures_arg_and_setting(
        self, settings
    ):
        """provision_tenant_schema runs fixtures when enabled and skips when disabled."""
        fake_tenant = SimpleNamespace(
            id="tenant-1", schema_name="acme", status="pending"
        )
        fake_tenant.create_schema = lambda **kwargs: None

        fake_qs = SimpleNamespace(update=lambda **kwargs: None)
        fake_model = SimpleNamespace(
            DoesNotExist=Exception,
            objects=SimpleNamespace(
                get=lambda id: fake_tenant,
                filter=lambda **kwargs: fake_qs,
            ),
        )

        with (
            patch("core.apps.tenants.tasks.get_tenant_model", return_value=fake_model),
            patch("core.apps.tenants.tasks.autodiscover_fixtures") as mock_auto,
            patch("core.apps.tenants.tasks.SeedFixtures") as mock_seed_cls,
        ):
            # Default setting is True
            provision_tenant_schema("tenant-1")
            mock_auto.assert_called_once()
            mock_seed_cls.return_value.run.assert_called_once_with(
                target_schemas=["acme"]
            )

            mock_auto.reset_mock()
            mock_seed_cls.reset_mock()

            # Explicit argument overrides setting
            provision_tenant_schema("tenant-1", seed_fixtures=False)
            mock_auto.assert_not_called()
            mock_seed_cls.assert_not_called()

            # Setting disabled via CORE_TENANTS_SETTINGS
            settings.CORE_TENANTS_SETTINGS = {"SEED_FIXTURES_ON_PROVISION": False}
            provision_tenant_schema("tenant-1")
            mock_auto.assert_not_called()
            mock_seed_cls.assert_not_called()
