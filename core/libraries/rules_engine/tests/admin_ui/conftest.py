"""
Shared fixtures and helpers for Rules Engine admin workbench UI tests.
"""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

import pytest
from django.test import Client
from django.urls import reverse
from django_tenants.utils import schema_context

from core.apps.users.factories import UserFactory
from core.libraries.rules_engine import get_rule_model
from core.libraries.rules_engine.tests.django.conftest import (
    ALL_RULE_CODENAMES,
    authoring_service,
    engine_service,
    fresh_cache,
    grant_rule_permissions,
    make_reference_fixture_1,
    make_reference_fixture_2,
    make_threshold_rule_definition,
    provision_test_tenant,
    rule_admin_user,
    second_tenant,
    tenant_schema,
)
from core.tests.conftest import (
    other_tenant_host,
    other_tenant_schema_name,
    tenant_host,
)

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = [
    "ALL_RULE_CODENAMES",
    "authoring_service",
    "engine_service",
    "fresh_cache",
    "grant_rule_permissions",
    "make_reference_fixture_1",
    "make_reference_fixture_2",
    "make_threshold_rule_definition",
    "provision_test_tenant",
    "rule_admin_user",
    "second_tenant",
    "tenant_schema",
]


def admin_url(suffix: str, *args: Any) -> str:
    """
    Reverse a namespaced Django Admin URL for the active swappable rule model.
    """
    opts = get_rule_model()._meta
    return reverse(
        f"private_admin:{opts.app_label}_{opts.model_name}_{suffix}", args=args
    )


def post_json(
    client: Client,
    url: str,
    payload: dict[str, Any],
    *,
    host: str = tenant_host,
    headers: dict[str, str] | None = None,
) -> Any:
    """
    Send a JSON POST request scoped to ``host``.
    """
    extra: dict[str, Any] = {"HTTP_HOST": host}
    if headers:
        extra.update(headers)
    return client.post(
        url,
        data=json.dumps(payload),
        content_type="application/json",
        **extra,
    )


def extract_workbench_config(html: str) -> dict[str, Any]:
    """
    Parse the ``re-workbench-config`` ``json_script`` payload from workbench HTML.
    """
    match = re.search(
        r'<script id="re-workbench-config" type="application/json">(.*?)</script>',
        html,
        re.DOTALL,
    )
    assert match is not None, "Expected re-workbench-config json_script in HTML."
    return json.loads(match.group(1))


@pytest.fixture
def make_staff_client(db: Any) -> Callable[..., tuple[Client, Any]]:
    """
    Return a factory creating an authenticated staff ``Client`` and user.
    """

    def _make(
        *codenames: str,
        is_staff: bool = True,
        is_superuser: bool = False,
        enforce_csrf_checks: bool = False,
    ) -> tuple[Client, Any]:
        user = UserFactory(
            is_active=True,
            is_staff=is_staff,
            is_superuser=is_superuser,
        )
        if codenames:
            grant_rule_permissions(user, *codenames)
        client = Client(enforce_csrf_checks=enforce_csrf_checks)
        client.force_login(user)
        return client, user

    return _make


@pytest.fixture
def admin_client_all(
    make_staff_client: Callable[..., tuple[Client, Any]],
) -> tuple[Client, Any]:
    """
    Provide a staff client and user holding every rules engine permission.
    """
    return make_staff_client(*ALL_RULE_CODENAMES)


@pytest.fixture
def other_tenant_admin_client(
    second_tenant: Any,
    db: Any,
) -> tuple[Client, Any, str]:
    """
    Provide a staff client, user, and host header for the secondary test tenant.
    """
    with schema_context(other_tenant_schema_name):
        user = UserFactory(is_active=True, is_staff=True)
        grant_rule_permissions(user, *ALL_RULE_CODENAMES)
        client = Client()
        client.force_login(user)
    return client, user, other_tenant_host
