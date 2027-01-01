"""
Shared fixtures and reference DSL builders for rules engine Django tests.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django_tenants.utils import schema_context

from core.apps.users.factories import UserFactory
from core.libraries.rules_engine.authoring import RuleAuthoringService
from core.libraries.rules_engine.cache import CompiledRuleCache
from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.permissions import (
    ADD_CODENAME,
    CHANGE_CODENAME,
    DEBUG_CODENAME,
    DELETE_CODENAME,
    EVALUATE_CODENAME,
    PUBLISH_CODENAME,
    RETIRE_CODENAME,
    VIEW_CODENAME,
)
from core.libraries.rules_engine.repositories import RuleRepository
from core.libraries.rules_engine.services import RuleEngineService
from core.tests.conftest import (
    _provision_tenant,
    other_tenant_host,
    other_tenant_schema_name,
    tenant_host,
    tenant_schema_name,
)

if TYPE_CHECKING:
    from collections.abc import Callable

ALL_RULE_CODENAMES: tuple[str, ...] = (
    VIEW_CODENAME,
    ADD_CODENAME,
    CHANGE_CODENAME,
    DELETE_CODENAME,
    EVALUATE_CODENAME,
    DEBUG_CODENAME,
    PUBLISH_CODENAME,
    RETIRE_CODENAME,
)


def grant_rule_permissions(user: Any, *codenames: str) -> Any:
    """
    Grant the requested rules engine permissions to ``user`` on the active model.
    """
    model = get_rule_model()
    meta = model._meta
    content_type = ContentType.objects.get_for_model(model)
    full_codenames = [
        f"{c}_{meta.model_name}"
        if c in {VIEW_CODENAME, ADD_CODENAME, CHANGE_CODENAME, DELETE_CODENAME}
        else c
        for c in codenames
    ]
    perms = Permission.objects.filter(
        content_type=content_type,
        codename__in=full_codenames,
    )
    user.user_permissions.add(*perms)
    # Clear Django's per-instance permission cache so new grants apply immediately.
    if hasattr(user, "_perm_cache"):
        delattr(user, "_perm_cache")
    if hasattr(user, "_user_perm_cache"):
        delattr(user, "_user_perm_cache")
    return user


def make_threshold_rule_definition(*, threshold: int = 50) -> dict[str, Any]:
    """
    Build a simple valid threshold rule definition with configurable ``threshold``.
    """
    return {
        "input_schema": {
            "type": "object",
            "properties": {"amount": {"type": "integer", "minimum": 0}},
            "required": ["amount"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "approved": {"type": "boolean"},
                "threshold_used": {"type": "integer"},
            },
            "required": ["approved", "threshold_used"],
            "additionalProperties": False,
        },
        "context": {"threshold": threshold},
        "rule": {
            "dsl_version": 1,
            "initial_state": "evaluate",
            "defaults": {"output": {"approved": False, "threshold_used": 0}},
            "states": {
                "evaluate": {
                    "strategy": "sequential",
                    "terminal": True,
                    "rules": [
                        {
                            "id": "set_threshold",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.threshold_used",
                                    "expression": "config.threshold",
                                },
                                {
                                    "action": "set",
                                    "target": "output.approved",
                                    "expression": "input.amount <= config.threshold",
                                },
                            ],
                        }
                    ],
                }
            },
        },
    }


def make_reference_fixture_1() -> dict[str, Any]:
    """
    Build parent issue #35 Reference Fixture 1 definition dict.
    """
    return {
        "input_schema": {
            "type": "object",
            "properties": {
                "values": {"type": "array", "items": {"type": "integer", "minimum": 0}},
                "flagged": {"type": "boolean"},
            },
            "required": ["values", "flagged"],
            "additionalProperties": False,
        },
        "output_schema": {
            "type": "object",
            "properties": {
                "total": {"type": "integer"},
                "labels": {"type": "array", "items": {"type": "string"}},
                "requires_review": {"type": "boolean"},
            },
            "required": ["total", "labels", "requires_review"],
            "additionalProperties": False,
        },
        "context": {"threshold": 50},
        "rule": {
            "dsl_version": 1,
            "initial_state": "initialize",
            "conflict_policy": "last_write_win",
            "defaults": {
                "facts": {},
                "output": {"total": 0, "labels": [], "requires_review": False},
            },
            "states": {
                "initialize": {
                    "rules": [
                        {
                            "id": "calculate_total",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "facts.total",
                                    "expression": "sum(input.values)",
                                },
                                {
                                    "action": "set",
                                    "target": "output.total",
                                    "expression": "facts.total",
                                },
                            ],
                        }
                    ],
                    "next": "classify",
                },
                "classify": {
                    "strategy": "sequential",
                    "rules": [
                        {
                            "id": "high_value",
                            "priority": 100,
                            "when": "facts.total > config.threshold",
                            "then": [
                                {
                                    "action": "append_unique",
                                    "target": "output.labels",
                                    "value": "high",
                                }
                            ],
                        },
                        {
                            "id": "flagged",
                            "priority": 90,
                            "when": "input.flagged",
                            "then": [
                                {
                                    "action": "append_unique",
                                    "target": "output.labels",
                                    "value": "flagged",
                                }
                            ],
                        },
                    ],
                    "transitions": [
                        {"when": "len(output.labels) > 0", "next": "review"},
                        {"next": "complete"},
                    ],
                },
                "review": {
                    "strategy": "first_match",
                    "rules": [
                        {
                            "id": "needs_review",
                            "priority": 100,
                            "when": "input.flagged or facts.total > config.threshold",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.requires_review",
                                    "value": True,
                                }
                            ],
                        },
                        {
                            "id": "review_fallback",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.requires_review",
                                    "value": False,
                                }
                            ],
                        },
                    ],
                    "next": "complete",
                },
                "complete": {"terminal": True},
            },
        },
    }


def make_reference_fixture_2() -> dict[str, Any]:
    """
    Build parent issue #35 Reference Fixture 2 definition dict.
    """
    schema: dict[str, Any] = {
        "type": "object",
        "properties": {"count": {"type": "integer", "minimum": 0}},
        "required": ["count"],
        "additionalProperties": False,
    }
    return {
        "input_schema": schema,
        "output_schema": copy.deepcopy(schema),
        "context": {},
        "rule": {
            "dsl_version": 1,
            "initial_state": "loop",
            "defaults": {"output": {"count": 0}},
            "states": {
                "loop": {
                    "rules": [
                        {
                            "id": "increment_until_target",
                            "when": "output.count < input.count",
                            "then": [
                                {
                                    "action": "increment",
                                    "target": "output.count",
                                    "value": 1,
                                }
                            ],
                        }
                    ],
                    "transitions": [
                        {"when": "output.count < input.count", "next": "loop"},
                        {"next": "complete"},
                    ],
                },
                "complete": {"terminal": True},
            },
        },
    }


def make_reference_fixture_3(
    *,
    strategy: str,
    conflict_policy: str,
) -> dict[str, Any]:
    """
    Build parent issue #35 Reference Fixture 3 definition dict.
    """
    return {
        "input_schema": {"type": "object"},
        "output_schema": {
            "type": "object",
            "properties": {"result": {"type": "string"}},
            "required": ["result"],
            "additionalProperties": False,
        },
        "context": {},
        "rule": {
            "dsl_version": 1,
            "initial_state": "decide",
            "conflict_policy": conflict_policy,
            "defaults": {"output": {}},
            "states": {
                "decide": {
                    "strategy": strategy,
                    "rules": [
                        {
                            "id": "write_a",
                            "priority": 100,
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.result",
                                    "value": "A",
                                }
                            ],
                        },
                        {
                            "id": "write_b",
                            "priority": 50,
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.result",
                                    "value": "B",
                                }
                            ],
                        },
                    ],
                    "terminal": True,
                }
            },
        },
    }


@pytest.fixture(scope="session", autouse=True)
def provision_test_tenant(django_db_setup: Any, django_db_blocker: Any) -> Any:
    """
    Provision the primary test tenant schema once per pytest session.
    """
    with django_db_blocker.unblock():
        return _provision_tenant(tenant_schema_name, tenant_host)


@pytest.fixture(scope="session")
def second_tenant(django_db_setup: Any, django_db_blocker: Any) -> Any:
    """
    Provision the secondary test tenant schema for cross-tenant isolation tests.
    """
    with django_db_blocker.unblock():
        return _provision_tenant(other_tenant_schema_name, other_tenant_host)


@pytest.fixture(autouse=True)
def tenant_schema(request: pytest.FixtureRequest) -> Any:
    """
    Switch database connection context to the test tenant schema for DB tests.
    """
    if "django_db" in request.keywords or "db" in request.fixturenames:
        with schema_context(tenant_schema_name):
            yield
    else:
        yield


@pytest.fixture
def rule_repository() -> RuleRepository:
    """
    Provide a tenant-scoped ``RuleRepository`` instance.
    """
    return RuleRepository()


@pytest.fixture
def fresh_cache() -> CompiledRuleCache:
    """
    Provide an isolated bounded LRU ``CompiledRuleCache`` per test.
    """
    return CompiledRuleCache(max_size=16)


@pytest.fixture
def authoring_service(
    rule_repository: RuleRepository,
    fresh_cache: CompiledRuleCache,
) -> RuleAuthoringService:
    """
    Provide a ``RuleAuthoringService`` wired to the test's isolated cache.
    """
    return RuleAuthoringService(repository=rule_repository, cache=fresh_cache)


@pytest.fixture
def engine_service(
    rule_repository: RuleRepository,
    fresh_cache: CompiledRuleCache,
) -> RuleEngineService:
    """
    Provide a ``RuleEngineService`` wired to the test's isolated cache.
    """
    return RuleEngineService(repository=rule_repository, cache=fresh_cache)


@pytest.fixture
def rule_admin_user(db: Any) -> Any:
    """
    Provide an active tenant user holding every rules engine permission.
    """
    user = UserFactory(is_active=True)
    return grant_rule_permissions(user, *ALL_RULE_CODENAMES)


@pytest.fixture
def grant_perms() -> Callable[..., Any]:
    """
    Return helper that grants selected rule permission codenames to a user.
    """
    return grant_rule_permissions
