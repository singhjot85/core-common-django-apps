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
from rest_framework.test import APIClient

from core.apps.security import get_security_key_model
from core.apps.security.constants import KeyStatus
from core.apps.security.factories import SecurityKeyFactory
from core.apps.users.factories import (
    UserFactory,  # adjust if the factory lives elsewhere
)

if typing.TYPE_CHECKING:
    from core.apps.tenants.models_abstract import AbstractDomain, AbstractTenants

tenant_schema_name = getattr(settings, "TENANT_SCHEMA_NAME", "test_schema")
tenant_host = "test.localhost"
other_tenant_schema_name = "other_schema"
other_tenant_host = "other.localhost"


def _provision_tenant(schema_name: str, host: str):
    """Create (or reuse) a ready tenant, its primary domain and its schema."""
    Tenant: type["AbstractTenants"] = get_tenant_model()
    Domain: type["AbstractDomain"] = get_tenant_domain_model()

    with schema_context(get_public_schema_name()):
        tenant, _ = Tenant.objects.get_or_create(
            schema_name=schema_name,
            defaults={
                "label": " ".join(schema_name.split("_")).title(),
                "is_active": True,
                "status": "ready",
            },
        )
        if tenant.status != "ready":
            tenant.status = "ready"
            tenant.save(update_fields=["status"])
        Domain.objects.update_or_create(
            domain=host,
            defaults={"tenant": tenant, "is_primary": True},
        )
        tenant.create_schema(check_if_exists=True, sync_schema=True, verbosity=0)
    return tenant


@pytest.fixture(scope="session", autouse=True)
def provision_test_tenant(django_db_setup, django_db_blocker):
    """
    Session-scoped tenant setup: provision the test tenant and schema once
    per pytest session after ``django_db_setup`` creates and migrates ``pytest_db``.
    """
    with django_db_blocker.unblock():
        return _provision_tenant(tenant_schema_name, tenant_host)


@pytest.fixture(scope="session")
def second_tenant(django_db_setup, django_db_blocker):
    """
    A second ready tenant for isolation tests. Created once per session, and
    only when a test asks for it, so suites that never need it do not pay for
    the extra schema migration.
    """
    with django_db_blocker.unblock():
        return _provision_tenant(other_tenant_schema_name, other_tenant_host)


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
def active_security_key(request, tenant_schema):
    """Ensure an active primary SecurityKey exists in the test tenant schema."""
    if "django_db" not in request.keywords and "db" not in request.fixturenames:
        return None
    path_parts = request.path.parts
    if "security" in path_parts or request.path.name == "test_security_lifecycle.py":
        return None
    SecurityKey = get_security_key_model()
    existing = SecurityKey.objects.filter(
        status=KeyStatus.ACTIVE, is_primary=True
    ).first()
    if existing is not None:
        return existing
    return SecurityKeyFactory()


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


@pytest.fixture
def tenant_client(db):
    """API client whose requests resolve to the test tenant through the Host header."""
    return APIClient(HTTP_HOST=tenant_host)


@pytest.fixture
def other_tenant_client(db, second_tenant):
    """API client whose requests resolve to the second tenant."""
    return APIClient(HTTP_HOST=other_tenant_host)


@pytest.fixture
def user(db):
    """A user in the test tenant's schema."""
    return UserFactory()


@pytest.fixture
def auth(user):
    """Return a function that authenticates a client as ``user`` and gives it back."""

    def _auth(client, as_user=None):
        client.force_authenticate(as_user or user)
        return client

    return _auth


@pytest.fixture
def run_on_commit(django_capture_on_commit_callbacks):
    """
    Context manager that executes deferred ``on_commit`` callbacks (what
    ``queue_task`` uses) when the block exits, and yields the captured callbacks.
    Usage: ``with run_on_commit() as callbacks: ...``
    """

    def _run():
        return django_capture_on_commit_callbacks(execute=True)

    return _run
