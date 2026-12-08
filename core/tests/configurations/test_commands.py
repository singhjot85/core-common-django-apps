"""
Unit tests for dev_setup management command, AutoDiscovery, and FileDataSource.
"""

import os
from contextlib import nullcontext
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django_tenants.utils import schema_context

from core.apps.tenants import get_domain_model, get_tenant_model
from core.libraries.seeder.management.commands.seed_development_data import (
    _create_tenant,
    auto_discover_seeders,
)
from core.libraries.seeder.management.commands.seed_fixtures import (
    autodiscover_fixtures,
)
from core.libraries.seeder.registry import seeder_registry
from core.seeder.datasource import FileDataSource
from core.utils.autodiscovery import AutoDiscovery, AutoDiscoveryError
from core.utils.checks import is_development, is_production


class TestEnvironmentChecks:
    """Verify is_development and is_production checks."""

    def test_is_development_in_dev_env(self, settings):
        settings.DEBUG = True
        settings.DJANGO_ENV = "dev"
        assert is_development() is True
        assert is_production() is False

    def test_is_development_in_prod_env(self, settings):
        settings.DEBUG = False
        settings.DJANGO_ENV = "production"
        assert is_development() is False
        assert is_production() is True


class TestAutoDiscovery:
    """Unit tests for AutoDiscovery and AutoDiscoveryMixin."""

    def test_autodiscovery_scans_and_imports_modules(self):
        discovery = AutoDiscovery(
            root_path=getattr(settings, "DEV_SETUP_DIR", None)
            or str(Path(__file__).resolve().parents[3] / "sample_project" / "setup"),
            scan_all=True,
            scan_depth=4,
            file_name=["seeder.py", "seeders.py"],
        )
        modules = discovery.autodiscover()
        assert isinstance(modules, list)
        assert len(modules) > 0
        module_names = [m.__name__ for m in modules]
        assert "sample_project.setup.seeders" in module_names

    def test_autodiscovery_validation_missing_root_path(self):
        with pytest.raises(AutoDiscoveryError, match="root_path"):
            AutoDiscovery(root_path="", file_name="seeder.py")

    def test_autodiscovery_validation_invalid_hooks(self, settings):
        with pytest.raises(AutoDiscoveryError, match="callable"):
            AutoDiscovery(
                root_path=settings.DEV_SETUP_DIR,
                file_name="seeders.py",
                pre_discovery_hooks=["not_a_callable"],
            )

    def test_autodiscovery_lifecycle_hooks(self, settings):
        hook_log = []

        def pre_hook(file_path):
            hook_log.append(f"pre:{file_path.name}")

        def post_hook(file_path, module):
            hook_log.append(f"post:{module.__name__}")

        discovery = AutoDiscovery(
            root_path=settings.DEV_SETUP_DIR,
            scan_all=False,
            scan_dirs=["."],
            file_name="seeders.py",
            pre_discovery_hooks=[pre_hook],
            post_discovery_hooks=[post_hook],
        )
        discovery.autodiscover()
        assert any("pre:seeders.py" in log for log in hook_log)
        assert any("post:sample_project.setup.seeders" in log for log in hook_log)

    def test_autodiscovery_nonexistent_root_path_raises(self):
        with pytest.raises(AutoDiscoveryError, match="does not exist relative to"):
            AutoDiscovery(root_path="nonexistent/directory/path", file_name="seeder.py")

    def test_autodiscovery_resolve_module_name_outside_base_dir_raises(self, settings):
        discovery = AutoDiscovery(
            root_path=settings.DEV_SETUP_DIR,
            file_name="seeders.py",
        )
        with pytest.raises(AutoDiscoveryError, match="not located within"):
            discovery._resolve_module_name(Path("/tmp/outside_module.py"))


class TestFileDataSource:
    """Unit tests for FileDataSource compiled and individual modes."""

    def test_file_data_source_compiled_mode(self, settings):
        ds = FileDataSource(
            os.path.join(settings.DEV_SETUP_DIR, "dev_users/users.json"),
            load_method=FileDataSource.LOAD_COMPILED,
        )
        data = ds.get_data()
        assert isinstance(data, list)
        assert len(data) > 0
        assert "username" in data[0]

    def test_file_data_source_individual_directory_mode(self, settings):
        ds = FileDataSource(
            os.path.join(settings.DEV_SETUP_DIR, "dev_customer"),
            load_method=FileDataSource.LOAD_INDIVIDUAL,
        )
        data = ds.get_data()
        assert isinstance(data, list)
        assert len(data) > 0

    def test_file_data_source_missing_file_raises(self):
        ds = FileDataSource("non_existent_directory_or_file.json")
        with pytest.raises(FileNotFoundError, match="does not exist relative to"):
            ds.get_data()

    def test_file_data_source_missing_absolute_path_raises(self):
        ds = FileDataSource("/tmp/definitely_not_existing_path_12345.json")
        with pytest.raises(FileNotFoundError, match="absolute path does not exist"):
            ds.get_data()

    def test_core_directories_isolated_from_host_base_dir_override(self, settings):
        """Host project overriding BASE_DIR must not break CORE_BASE_DIR or CORE_APP_DIR data loading."""
        settings.BASE_DIR = Path("/non/existent/host/project/root")
        ds = FileDataSource(
            os.path.join(
                settings.CORE_BASE_DIR.parent,
                "sample_project/setup/dev_users/users.json",
            )
        )
        data = ds.get_data()
        assert isinstance(data, list)
        assert len(data) > 0


class TestSeedFixturesCommand:
    """Unit tests for seed_fixtures management command."""

    def test_seed_fixtures_runs_in_production_and_dev(self, settings):
        settings.DEBUG = False
        settings.DJANGO_ENV = "production"

        out = StringIO()
        with patch(
            "core.libraries.seeder.management.commands.seed_fixtures.SeedFixtures.run"
        ) as mock_run:
            mock_run.return_value = []
            call_command("seed_fixtures", stdout=out)
            assert mock_run.called

        assert "Fixture seeding completed successfully." in out.getvalue()

    def test_autodiscover_fixtures_loads_app_fixtures(self):
        discovered = autodiscover_fixtures()
        assert len(discovered) > 0


class TestSeedDevelopmentDataCommand:
    """Unit tests for seed_development_data management command."""

    def test_seed_development_data_raises_in_production(self, settings):
        settings.DEBUG = False
        settings.DJANGO_ENV = "production"

        with pytest.raises(CommandError, match="development environment"):
            call_command("seed_development_data")

    def test_seed_development_data_executes_in_development(self, settings):
        settings.DEBUG = True
        settings.DJANGO_ENV = "dev"

        out = StringIO()
        with (
            patch(
                "core.libraries.seeder.management.commands.seed_development_data.transaction.atomic",
                return_value=nullcontext(),
            ),
            patch(
                "core.libraries.seeder.management.commands.seed_development_data._seed_dev_tenants",
                return_value=["Public"],
            ) as mock_tenants,
            patch(
                "core.libraries.seeder.management.commands.seed_development_data.SeedDevelopmentData.run"
            ) as mock_run,
        ):
            mock_run.return_value = ["dummy_seeded_instance"]
            call_command("seed_development_data", stdout=out)
            assert mock_tenants.called
            assert mock_run.called

        assert "Development seeding completed successfully." in out.getvalue()

    def test_auto_discover_seeders_registers_seeders(self):
        auto_discover_seeders()
        registry = seeder_registry.registry
        assert "dev_customer_seeder" in registry
        assert "dev_user_seeder" in registry


@pytest.mark.django_db
class TestAddDevTenants:
    """Unit tests for add_dev_tenants and _create_tenant."""

    def test_create_tenant_with_type_organization(self):
        """Verifies _create_tenant succeeds when type is passed in kwargs."""
        Domain = get_domain_model()

        with schema_context("public"):
            tenant = _create_tenant(
                "test_org_type",
                "testorgtype.localhost",
                label="Test Org Type",
                type="organization",
            )
            assert tenant is not None
            assert tenant.type == "organization"
            assert tenant.label == "Test Org Type"
            assert Domain.objects.filter(
                tenant=tenant, domain="testorgtype.localhost"
            ).exists()

    def test_create_tenant_idempotent(self):
        """Calling _create_tenant again does not duplicate or raise."""
        Tenants = get_tenant_model()

        with schema_context("public"):
            first_run = _create_tenant(
                "test_org_update",
                "testorgupdate.localhost",
                label="Initial Label",
                type="organization",
            )
            assert first_run is not None
            assert first_run.label == "Initial Label"
            assert first_run.type == "organization"

            # Second run returns None because tenant was not newly created
            second_run = _create_tenant(
                "test_org_update",
                "testorgupdate.localhost",
                label="Initial Label",
                type="organization",
            )
            assert second_run is None

            existing_tenant = Tenants.objects.get(schema_name="test_org_update")
            assert existing_tenant.label == "Initial Label"
            assert existing_tenant.type == "organization"

    def test_create_tenant_non_multitenant_returns_none(self):
        """_create_tenant returns None when not in multi-tenant environment."""
        with patch(
            "core.libraries.seeder.management.commands.seed_development_data.is_multi_tenant",
            return_value=False,
        ):
            result = _create_tenant("test_schema", "test.localhost")
            assert result is None

    def test_seed_development_data_calls_seed_dev_tenants(self, settings):
        """seed_development_data seeds tenants before dev models."""
        settings.DEBUG = True
        settings.DJANGO_ENV = "dev"

        out = StringIO()
        with (
            patch(
                "core.libraries.seeder.management.commands.seed_development_data._seed_dev_tenants",
                return_value=["Test Org"],
            ) as mock_tenants,
            patch(
                "core.libraries.seeder.management.commands.seed_development_data.SeedDevelopmentData.run",
                return_value=[],
            ),
        ):
            call_command("seed_development_data", stdout=out)
            mock_tenants.assert_called_once_with(sync_migrate=True)

        assert "Tenants seeded: ['Test Org']" in out.getvalue()

    def test_seed_dev_tenants_calls_create_schema_when_sync_migrate(self):
        """_seed_dev_tenants calls tenant.create_schema synchronously for created tenants."""
        from unittest.mock import MagicMock  # noqa: PLC0415

        from core.libraries.seeder.management.commands.seed_development_data import (  # noqa: PLC0415
            _seed_dev_tenants,
        )

        mock_tenant = MagicMock(label="Acme", schema_name="acme")
        with (
            patch(
                "core.libraries.seeder.management.commands.seed_development_data._create_tenant",
                side_effect=[None, mock_tenant],
            ),
            patch(
                "core.libraries.seeder.management.commands.seed_development_data.is_multi_tenant",
                return_value=True,
            ),
            patch("os.path.exists", return_value=True),
            patch(
                "builtins.open",
                create=True,
            ),
            patch(
                "json.load",
                return_value=[{"schema_name": "acme", "domain": "acme.localhost"}],
            ),
        ):
            tenants = _seed_dev_tenants(sync_migrate=True)

        assert tenants == ["Acme"]
        mock_tenant.create_schema.assert_called_once_with(
            check_if_exists=True, sync_schema=True, verbosity=0
        )
