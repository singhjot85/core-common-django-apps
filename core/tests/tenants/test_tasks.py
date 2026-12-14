"""Tests for ``core.apps.tenants.tasks.provision_tenant_schema``."""

from unittest.mock import patch

import pytest

from core.apps.tenants import get_tenant_model
from core.apps.tenants.constants import TenantStatus
from core.apps.tenants.factories import TenantFactory
from core.apps.tenants.tasks import provision_tenant_schema

Tenant = get_tenant_model()


@pytest.mark.django_db
class TestProvisionTenantSchema:
    def test_empty_tenant_id_returns_without_error(self, public_schema):
        """Passing an empty tenant_id exits cleanly."""
        assert provision_tenant_schema("", seed_fixtures=False) is None

    def test_missing_tenant_id_returns_without_error(self, public_schema):
        """Passing an unknown tenant_id exits cleanly without raising."""
        assert (
            provision_tenant_schema(
                "00000000-0000-0000-0000-000000000000", seed_fixtures=False
            )
            is None
        )

    def test_already_ready_tenant_is_idempotent(self, public_schema):
        """A READY tenant is skipped without calling create_schema."""
        tenant = TenantFactory(status=TenantStatus.READY)

        with patch.object(Tenant, "create_schema") as mock_create:
            provision_tenant_schema(str(tenant.id), seed_fixtures=False)

        mock_create.assert_not_called()

    def test_provisions_tenant_and_marks_ready(self, public_schema):
        """Provisioning calls create_schema and transitions tenant status to READY."""
        tenant = TenantFactory(status=TenantStatus.PROVISIONING)

        with patch.object(Tenant, "create_schema") as mock_create:
            provision_tenant_schema(str(tenant.id), seed_fixtures=False)

        mock_create.assert_called_once_with(
            check_if_exists=True, sync_schema=True, verbosity=1
        )
        tenant.refresh_from_db()
        assert tenant.status == TenantStatus.READY

    def test_failure_marks_tenant_failed_and_reraises(self, public_schema):
        """When create_schema raises, tenant status becomes FAILED and error propagates."""
        tenant = TenantFactory(status=TenantStatus.PROVISIONING)

        with patch.object(
            Tenant, "create_schema", side_effect=RuntimeError("schema error")
        ):
            with pytest.raises(RuntimeError, match="schema error"):
                provision_tenant_schema(str(tenant.id), seed_fixtures=False)

        tenant.refresh_from_db()
        assert tenant.status == TenantStatus.FAILED
