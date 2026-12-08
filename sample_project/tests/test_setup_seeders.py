"""
Tests validating sample_project development setup JSON files and seeders.
"""

import json
import pathlib

import pytest

SETUP_DIR = pathlib.Path(__file__).resolve().parents[1] / "setup"


class TestDevSetupJSONFiles:
    """Validate that all sample_project dev setup JSON files exist and are valid."""

    DEV_PATHS = [
        SETUP_DIR / "tenants.json",
        SETUP_DIR / "users" / "dev_users" / "users.json",
        SETUP_DIR / "crm" / "dev_customer" / "charlie.json",
        SETUP_DIR / "crm" / "dev_customer" / "diana.json",
        SETUP_DIR / "invoices" / "dev_billing_organization" / "organizations.json",
        SETUP_DIR / "invoices" / "dev_organization_email" / "emails.json",
        SETUP_DIR / "invoices" / "dev_organization_phone" / "phones.json",
        SETUP_DIR / "invoices" / "dev_invoice_party" / "parties.json",
        SETUP_DIR / "invoices" / "dev_invoice_party_email" / "emails.json",
        SETUP_DIR / "invoices" / "dev_invoice_party_phone" / "phones.json",
        SETUP_DIR / "invoices" / "dev_invoice_item" / "items.json",
    ]

    @pytest.mark.parametrize(
        "dev_path", DEV_PATHS, ids=lambda p: str(p.relative_to(SETUP_DIR))
    )
    def test_dev_json_exists(self, dev_path):
        """Each dev setup JSON file must exist."""
        assert dev_path.exists(), f"Missing dev fixture: {dev_path}"

    @pytest.mark.parametrize(
        "dev_path", DEV_PATHS, ids=lambda p: str(p.relative_to(SETUP_DIR))
    )
    def test_dev_json_is_valid(self, dev_path):
        """Each dev JSON file must be parseable and non-empty."""
        if not dev_path.exists():
            pytest.skip(f"File missing: {dev_path}")

        data = json.loads(dev_path.read_text())
        assert isinstance(data, (list, dict))
        assert len(data) > 0

    def test_dev_tenants_have_schema_definition(self):
        """Dev tenants should define tenant configurations."""
        path = SETUP_DIR / "tenants.json"
        data = json.loads(path.read_text())
        schemas = {entry["schema_name"] for entry in data}
        assert {"acme", "blackrock"}.issubset(schemas)

    def test_dev_users_cover_superusers_and_regular(self):
        """Dev users should define superuser and regular users."""
        path = SETUP_DIR / "users" / "dev_users" / "users.json"
        data = json.loads(path.read_text())
        superusers = [u for u in data if u.get("create_superuser")]
        regular_users = [u for u in data if not u.get("create_superuser")]
        assert len(superusers) >= 1
        assert len(regular_users) >= 1
