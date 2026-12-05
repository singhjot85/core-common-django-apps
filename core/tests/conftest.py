import os
import shutil
import typing

import pytest
from django.conf import settings
from django_tenants.utils import (
    get_public_schema_name,
    get_tenant_domain_model,
    get_tenant_model,
    schema_context,
)

if typing.TYPE_CHECKING:
    from core.apps.tenants.models_abstract import AbstractDomain, AbstractTenants

tenant_schema_name = getattr(settings, "TENANT_SCHEMA_NAME", "test_schema")


@pytest.fixture(scope="session", autouse=True)
def provision_test_tenant(django_db_setup, django_db_blocker):
    """
    Session-scoped tenant setup: provision the test tenant and schema once
    per pytest session after ``django_db_setup`` creates and migrates ``pytest_db``.
    """
    Tenant: type["AbstractTenants"] = get_tenant_model()
    Domain: type["AbstractDomain"] = get_tenant_domain_model()

    with django_db_blocker.unblock():
        with schema_context(get_public_schema_name()):
            tenant, _ = Tenant.objects.get_or_create(
                schema_name=tenant_schema_name,
                defaults={
                    "label": " ".join(tenant_schema_name.split("_")).title(),
                    "is_active": True,
                    "status": "ready",
                },
            )
            if tenant.status != "ready":
                tenant.status = "ready"
                tenant.save(update_fields=["status"])
            Domain.objects.update_or_create(
                domain="test.localhost",
                defaults={"tenant": tenant, "is_primary": True},
            )
            tenant.create_schema(check_if_exists=True, sync_schema=True, verbosity=0)


@pytest.fixture
def public_schema(db):
    """
    Switch to public schema for tests.
    """
    with schema_context(get_public_schema_name()):
        yield


@pytest.fixture(autouse=True)
def tenant_schema(request):
    """Switch execution context to the test tenant schema for database tests."""
    if "django_db" in request.keywords or "db" in request.fixturenames:
        with schema_context(tenant_schema_name):
            yield
    else:
        yield


@pytest.fixture(autouse=True)
def cleanup_media():
    """
    Ensure files uploaded to storage during tests in the tenant schema are deleted after each test.
    """
    yield
    media_root = getattr(settings, "MEDIA_ROOT", None)
    if media_root:
        test_media_dir = os.path.join(media_root, tenant_schema_name)
        if os.path.exists(test_media_dir):
            shutil.rmtree(test_media_dir, ignore_errors=True)
