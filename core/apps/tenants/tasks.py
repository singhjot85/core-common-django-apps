# core/apps/tenants/tasks.py
import logging
import typing

from celery import shared_task
from django.conf import settings
from django_tenants.utils import get_tenant_model

from core.apps.tenants import app_settings
from core.apps.tenants.constants import TenantStatus
from core.libraries.seeder.management.commands.seed_fixtures import (
    autodiscover_fixtures,
)
from core.libraries.seeder.runner import SeedFixtures

if typing.TYPE_CHECKING:
    from .models import Tenants

LOGGER = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue=settings.CELERY_QUEUE_HEAVY,
)
def provision_tenant_schema(
    self,
    tenant_id: str,
    seed_fixtures: bool | None = None,
):
    """
    Provision a tenant schema for creation, the scehma is not created on main thread its offloaded to an task queue
    """
    if not tenant_id:
        LOGGER.error("Tenant id not provided.")
        return

    TenantModel: type["Tenants"] = get_tenant_model()

    try:
        tenant = TenantModel.objects.get(id=tenant_id)
    except TenantModel.DoesNotExist:
        LOGGER.error(f"Tenant {tenant_id} not found.")
        return

    if tenant.status == TenantStatus.READY:
        LOGGER.info(f"Tenant {tenant.schema_name} is already provisioned and READY.")
        return

    try:
        LOGGER.info(f"Starting schema creation for tenant: {tenant.schema_name}")

        # 1. Create Postgres schema if not exists
        # 2. Run migrate_schemas command targeting only this schema
        tenant.create_schema(check_if_exists=True, sync_schema=True, verbosity=1)

        # 3. Seed tenant-scoped production fixtures for the newly provisioned schema
        should_seed = (
            app_settings.SEED_FIXTURES_ON_PROVISION
            if seed_fixtures is None
            else seed_fixtures
        )
        if should_seed:
            autodiscover_fixtures()
            SeedFixtures().run(target_schemas=[tenant.schema_name])

        # 4. Mark tenant as READY
        TenantModel.objects.filter(id=tenant.id).update(status=TenantStatus.READY)
        LOGGER.info(f"Tenant {tenant.schema_name} provisioned successfully.")

    except Exception as exc:
        LOGGER.exception(
            f"Failed to migrate schema for tenant {tenant.schema_name}: {exc}"
        )
        TenantModel.objects.filter(id=tenant.id).update(status=TenantStatus.FAILED)
        raise exc
