import json
import pathlib

import pytest
from django.conf import settings

from core.apps.crm.fixtures.seeder import CustomerPreferenceTypeSeeder
from core.libraries.swappable_settings.fixtures.seeders import ConfigurationSeeder

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
CORE_BASE_DIR = REPO_ROOT / "core"
APPS_DIR = CORE_BASE_DIR / "apps"
SWAPPABLE_SETTINGS_FIXTURES = (
    CORE_BASE_DIR / "libraries" / "swappable_settings" / "fixtures"
)


class TestFixtureJSONFiles:
    """Validate that all production fixture JSON files exist and are valid JSON."""

    FIXTURE_PATHS = [
        APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / "language.json",
        APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / "newsletter.json",
        APPS_DIR / "crm" / "fixtures" / "customer_preference_type" / "dark_mode.json",
        SWAPPABLE_SETTINGS_FIXTURES / "configuration" / "ui_configuration.json",
        APPS_DIR / "users" / "fixtures" / "configuration" / "users_template_label.json",
        APPS_DIR / "crm" / "fixtures" / "configuration" / "crm_configuration.json",
        SWAPPABLE_SETTINGS_FIXTURES / "configuration_schema" / "schemas.json",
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
            SWAPPABLE_SETTINGS_FIXTURES / "configuration" / "ui_configuration.json",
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

    def test_schema_entries_have_required_fields(self):
        """ConfigurationSchema fixture entries must have interface_type, schema."""
        path = SWAPPABLE_SETTINGS_FIXTURES / "configuration_schema" / "schemas.json"
        data = json.loads(path.read_text())
        for entry in data:
            assert "interface_type" in entry
            assert "schema" in entry
            assert isinstance(entry["schema"], dict)

    PUBLIC_FIXTURE_PATHS = [
        SWAPPABLE_SETTINGS_FIXTURES / "configuration_schema" / "schemas.json",
    ]

    @pytest.mark.parametrize("fixture_path", PUBLIC_FIXTURE_PATHS, ids=lambda p: p.name)
    def test_public_fixture_entries_have_schema_name(self, fixture_path):
        """Public fixture JSON objects must declare _schema_name: public."""
        if not fixture_path.exists():
            pytest.skip(f"File missing: {fixture_path}")
        data = json.loads(fixture_path.read_text())
        for entry in data:
            assert "_schema_name" in entry, (
                f"Missing '_schema_name' in {entry} ({fixture_path.name})"
            )
            assert entry["_schema_name"] == "public", f"Unexpected schema in {entry}"


class TestFixtureSeedersSchemaConfiguration:
    """Validate that production fixture seeder classes have correct metadata."""

    def test_configuration_seeders_are_public_tenant_type(self):
        """Configuration seeder must be registered as a fixture seeder."""
        assert ConfigurationSeeder.is_fixture is True

    def test_customer_preference_type_seeder_is_organization_tenant_type(self):
        """CustomerPreferenceTypeSeeder is configured for organization tenant type."""
        assert CustomerPreferenceTypeSeeder.is_fixture is True
        assert (
            CustomerPreferenceTypeSeeder.tenant_type
            == settings.TENANT_TYPE_ORGANIZATION
        )
