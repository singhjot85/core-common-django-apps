"""Tests for ``core.apps.tenants`` models and managers."""

import pytest
from django.db import transaction

from core.apps.tenants import get_tenant_model
from core.apps.tenants.constants import TenantStatus
from core.apps.tenants.factories import TenantFactory

Tenant = get_tenant_model()


@pytest.mark.django_db
class TestAbstractTenants:
    def test_save_new_provisioning_tenant_queues_schema_task_on_commit(
        self, public_schema, django_capture_on_commit_callbacks
    ):
        """Creating a PROVISIONING tenant queues provision_tenant_schema on commit."""
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            tenant = TenantFactory(status=TenantStatus.PROVISIONING)

        assert tenant.public_id.startswith(f"Tenant-{tenant.label}-")
        assert len(callbacks) == 1

    def test_save_new_ready_tenant_does_not_queue_provisioning(
        self, public_schema, django_capture_on_commit_callbacks
    ):
        """Creating an already READY tenant does not queue provision_tenant_schema."""
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            TenantFactory(status=TenantStatus.READY)

        assert callbacks == []

    def test_save_existing_tenant_does_not_requeue_provisioning(
        self, public_schema, django_capture_on_commit_callbacks
    ):
        """Updating an existing tenant does not re-queue provision_tenant_schema."""
        tenant = TenantFactory(status=TenantStatus.PROVISIONING)

        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            tenant.label = "Updated Label"
            tenant.save()

        assert callbacks == []

    def test_rolled_back_tenant_creation_does_not_queue_provisioning(
        self, public_schema, django_capture_on_commit_callbacks
    ):
        """Rolling back tenant creation never dispatches provision_tenant_schema."""

        def _create_and_fail():
            with transaction.atomic():
                TenantFactory(status=TenantStatus.PROVISIONING)
                raise RuntimeError("force rollback")

        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            with pytest.raises(RuntimeError):
                _create_and_fail()

        assert callbacks == []

    def test_str_returns_label_and_public_id(self, public_schema):
        """String representation includes tenant label and public_id."""
        tenant = TenantFactory(label="Acme", public_id="Tenant-Acme-123")

        assert str(tenant) == "Acme - Tenant-Acme-123"


@pytest.mark.django_db
class TestTenantManager:
    def test_provisioned_returns_only_active_ready_tenants(self, public_schema):
        """provisioned() filters to active, non-removed READY tenants."""
        ready = TenantFactory(status=TenantStatus.READY, is_active=True)
        TenantFactory(status=TenantStatus.PROVISIONING, is_active=True)
        TenantFactory(status=TenantStatus.READY, is_active=False)

        ids = set(Tenant.objects.provisioned().values_list("id", flat=True))

        assert ready.id in ids
        assert len(ids) >= 1
        assert all(
            t.status == TenantStatus.READY and t.is_active
            for t in Tenant.objects.provisioned()
        )

    def test_provisioning_returns_only_active_provisioning_tenants(self, public_schema):
        """provisioning() filters to active, non-removed PROVISIONING tenants."""
        prov = TenantFactory(status=TenantStatus.PROVISIONING, is_active=True)
        TenantFactory(status=TenantStatus.READY, is_active=True)
        TenantFactory(status=TenantStatus.PROVISIONING, is_active=False)

        ids = set(Tenant.objects.provisioning().values_list("id", flat=True))

        assert prov.id in ids
        assert all(
            t.status == TenantStatus.PROVISIONING and t.is_active
            for t in Tenant.objects.provisioning()
        )
