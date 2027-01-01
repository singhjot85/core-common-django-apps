"""
Tenant-isolation tests for rule persistence, resolution, and compiled-plan cache.
"""

from __future__ import annotations

from typing import Any

import pytest
from django_tenants.utils import get_public_schema_name, schema_context

from core.libraries.rules_engine.core.exceptions import RuleVersionNotFoundError
from core.libraries.rules_engine.exceptions import RuleTenantContextError
from core.libraries.rules_engine.runtime import get_current_schema_name
from core.libraries.rules_engine.tests.django.conftest import (
    make_threshold_rule_definition,
)
from core.tests.conftest import other_tenant_schema_name, tenant_schema_name


@pytest.mark.django_db
class TestRuleTenantIsolation:
    """
    Verify strict schema isolation across DB queries, execution, and cache keys.
    """

    def test_same_name_and_version_execute_independently_across_tenants(
        self,
        second_tenant: Any,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
        fresh_cache: Any,
    ) -> None:
        """
        Two tenants with identical (name, version) and different configs never leak DB or cache state.
        """
        defn_a = make_threshold_rule_definition(threshold=100)
        defn_b = make_threshold_rule_definition(threshold=50)

        with schema_context(tenant_schema_name):
            draft_a = authoring_service.create_draft(
                rule_admin_user,
                name="credit-check",
                version="1.0.0",
                **defn_a,
            )
            authoring_service.publish(
                rule_admin_user,
                draft_a.pk,
                revision_token=authoring_service.revision_token(draft_a),
            )

        with schema_context(other_tenant_schema_name):
            # Create an authorized user inside the second tenant schema.
            from core.apps.users.factories import UserFactory  # noqa: PLC0415
            from core.libraries.rules_engine.tests.django.conftest import (  # noqa: PLC0415
                ALL_RULE_CODENAMES,
                grant_rule_permissions,
            )

            other_user = grant_rule_permissions(
                UserFactory(is_active=True), *ALL_RULE_CODENAMES
            )
            draft_b = authoring_service.create_draft(
                other_user,
                name="credit-check",
                version="1.0.0",
                **defn_b,
            )
            authoring_service.publish(
                other_user,
                draft_b.pk,
                revision_token=authoring_service.revision_token(draft_b),
            )

        with schema_context(tenant_schema_name):
            res_a = engine_service.execute("credit-check", {"amount": 75})
        with schema_context(other_tenant_schema_name):
            res_b = engine_service.execute("credit-check", {"amount": 75})

        assert res_a["rule_response"] == {"approved": True, "threshold_used": 100}
        assert res_b["rule_response"] == {"approved": False, "threshold_used": 50}
        assert res_a["id"] != res_b["id"]
        assert fresh_cache.stats()["size"] == 2

        with schema_context(other_tenant_schema_name):
            with pytest.raises(RuleVersionNotFoundError):
                authoring_service.get_version(other_user, draft_a.pk)

    def test_public_schema_raises_tenant_context_error(
        self,
        engine_service: Any,
    ) -> None:
        """
        Accessing rules from the public schema fails fast with RuleTenantContextError.
        """
        from core.libraries.rules_engine import get_rule_model  # noqa: PLC0415

        rule_model = get_rule_model()
        with schema_context(get_public_schema_name()):
            with pytest.raises(RuleTenantContextError):
                get_current_schema_name()
            with pytest.raises(RuleTenantContextError):
                rule_model.objects.resolve_latest("any-rule")
            with pytest.raises(RuleTenantContextError):
                engine_service.execute("any-rule", {})

    def test_missing_schema_name_raises_tenant_context_error(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """
        Missing or blank connection.schema_name raises RuleTenantContextError.
        """
        from django.db import connection  # noqa: PLC0415

        monkeypatch.setattr(connection, "schema_name", "")
        with pytest.raises(RuleTenantContextError):
            get_current_schema_name()
