"""
Tests for dry-run evaluation, trace debugging, byte caps, CSRF, auth,
per-action permissions, and cross-tenant security isolation.
"""

from __future__ import annotations

from typing import Any

import pytest
from django.test import Client, RequestFactory
from django_tenants.utils import schema_context

from core.libraries.admin_settings.sites import private_admin_site
from core.libraries.rules_engine import get_rule_model
from core.libraries.rules_engine.admin_views import rules_list_view
from core.libraries.rules_engine.factories import RuleEngineRulesFactory
from core.libraries.rules_engine.permissions import (
    EVALUATE_CODENAME,
    VIEW_CODENAME,
)
from core.libraries.rules_engine.tests.admin_ui.conftest import (
    ALL_RULE_CODENAMES,
    admin_url,
    make_reference_fixture_1,
    make_threshold_rule_definition,
    post_json,
)
from core.tests.conftest import other_tenant_schema_name, tenant_host


@pytest.mark.django_db
class TestDryRunAndTrace:
    """
    Verify saved and candidate dry-run evaluation, error envelopes, and trace auth.
    """

    def test_saved_and_candidate_dry_run_reference_fixture(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Saved and unsaved dry-run execute Reference Fixture 1 and return trace.
        """
        client, _ = admin_client_all
        fixture = make_reference_fixture_1()
        rule = RuleEngineRulesFactory(name="ref-fixture-1", **fixture)
        payload = {"values": [30, 40], "flagged": True}

        saved_resp = post_json(
            client,
            admin_url("workbench_rule_dry_run", rule.pk),
            {"payload": payload, "trace_level": "debug"},
        )
        saved_result = saved_resp.json()["result"]

        assert saved_resp.status_code == 200
        assert saved_result["rule_response"] == {
            "total": 70,
            "labels": ["high", "flagged"],
            "requires_review": True,
        }
        assert saved_result["final_state"] == "complete"
        assert saved_result["states_visited"] == [
            "initialize",
            "classify",
            "review",
            "complete",
        ]
        assert len(saved_result["trace"]) > 0

        cand_resp = post_json(
            client,
            admin_url("workbench_dry_run_candidate"),
            {
                "candidate": fixture,
                "payload": {"values": [10], "flagged": False},
                "trace_level": "basic",
            },
        )
        cand_result = cand_resp.json()["result"]

        assert cand_resp.status_code == 200
        assert cand_result["rule_response"] == {
            "total": 10,
            "labels": [],
            "requires_review": False,
        }

    def test_dry_run_input_failure_returns_typed_error_without_rule_response(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Invalid dry-run input returns 422 typed error with no rule_response key.
        """
        client, _ = admin_client_all
        rule = RuleEngineRulesFactory(
            name="strict-input",
            **make_reference_fixture_1(),
        )

        response = post_json(
            client,
            admin_url("workbench_rule_dry_run", rule.pk),
            {"payload": {"values": "not-a-list", "flagged": False}},
        )
        body = response.json()

        assert response.status_code == 422
        assert body["ok"] is False
        assert "rule_response" not in body
        assert "rule_response" not in (body["error"].get("details") or {})

    def test_trace_level_denied_without_debug_rule_permission(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Evaluator without debug_rule gets 403 for trace_level!=off and 200 for off.
        """
        client, _ = make_staff_client(VIEW_CODENAME, EVALUATE_CODENAME)
        rule = RuleEngineRulesFactory(**make_threshold_rule_definition())

        denied = post_json(
            client,
            admin_url("workbench_rule_dry_run", rule.pk),
            {"payload": {"amount": 25}, "trace_level": "basic"},
        )
        allowed = post_json(
            client,
            admin_url("workbench_rule_dry_run", rule.pk),
            {"payload": {"amount": 25}, "trace_level": "off"},
        )

        assert denied.status_code == 403
        assert allowed.status_code == 200
        assert allowed.json()["result"]["rule_response"]["approved"] is True
        assert allowed.json()["result"]["trace"] == []

    def test_payload_exceeding_byte_cap_returns_413(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Request body exceeding configured MAX_SNAPSHOT+MAX_DRY_RUN cap returns 413.
        """
        client, _ = admin_client_all
        oversized = '{"payload": {"blob": "' + ("x" * 750_000) + '"}}'

        response = client.post(
            admin_url("workbench_dry_run_candidate"),
            data=oversized,
            content_type="application/json",
            HTTP_HOST=tenant_host,
        )

        assert response.status_code == 413
        assert response.json()["ok"] is False
        assert response.json()["error"]["code"] == "payload_size_exceeded"


@pytest.mark.django_db
class TestSecurityTenantAndCsrf:
    """
    Verify authentication, cross-tenant 404 isolation, public rejection, and CSRF.
    """

    def test_cross_tenant_rule_uuid_returns_404(
        self,
        admin_client_all: tuple[Any, Any],
        other_tenant_admin_client: tuple[Any, Any, str],
    ) -> None:
        """
        Accessing another tenant's rule UUID returns 404 across admin endpoints.
        """
        client_a, _ = admin_client_all
        client_b, _, host_b = other_tenant_admin_client
        with schema_context(other_tenant_schema_name):
            other_rule = RuleEngineRulesFactory(name="secret-tenant-b-rule")

        detail_resp = client_a.get(
            admin_url("workbench_rule_detail", other_rule.pk),
            HTTP_HOST=tenant_host,
        )
        dry_run_resp = post_json(
            client_a,
            admin_url("workbench_rule_dry_run", other_rule.pk),
            {"payload": {}},
            host=tenant_host,
        )
        # Confirm it exists under its own tenant host.
        own_resp = client_b.get(
            admin_url("workbench_rule_detail", other_rule.pk),
            HTTP_HOST=host_b,
        )

        assert detail_resp.status_code == 404
        assert dry_run_resp.status_code == 404
        assert own_resp.status_code == 200

    def test_anonymous_and_non_staff_are_redirected_to_login(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Anonymous and non-staff users cannot access workbench HTML or JSON APIs.
        """
        anon = Client()
        anon_page = anon.get(admin_url("workbench"), HTTP_HOST=tenant_host)
        anon_api = anon.get(admin_url("workbench_rules"), HTTP_HOST=tenant_host)

        non_staff_client, _ = make_staff_client(VIEW_CODENAME, is_staff=False)
        non_staff_api = non_staff_client.get(
            admin_url("workbench_rules"),
            HTTP_HOST=tenant_host,
        )

        assert anon_page.status_code == 302
        assert anon_api.status_code == 302
        assert non_staff_api.status_code == 302

    def test_csrf_enforced_on_mutating_posts(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Mutating POSTs fail with 403 without a CSRF token and succeed with one.
        """
        client, _ = make_staff_client(
            *ALL_RULE_CODENAMES,
            enforce_csrf_checks=True,
        )

        no_csrf = post_json(
            client,
            admin_url("workbench_rule_create"),
            {"name": "csrf-blocked", **make_threshold_rule_definition()},
        )
        assert no_csrf.status_code == 403

        # Fetching the workbench page sets the CSRF cookie.
        page = client.get(admin_url("workbench"), HTTP_HOST=tenant_host)
        assert page.status_code == 200
        csrf_token = client.cookies["csrftoken"].value

        with_csrf = post_json(
            client,
            admin_url("workbench_rule_create"),
            {"name": "csrf-allowed", **make_threshold_rule_definition()},
            headers={"HTTP_X_CSRFTOKEN": csrf_token},
        )
        assert with_csrf.status_code == 201

    def test_public_schema_rejected_with_403(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Admin JSON endpoints reject execution when the active schema is public.
        """
        _, user = admin_client_all
        request = RequestFactory().get(
            "/admin/rules_engine/ruleenginerules/workbench/api/rules/"
        )
        request.user = user
        model_admin = private_admin_site._registry[get_rule_model()]

        with schema_context("public"):
            response = rules_list_view(request, model_admin)

        assert response.status_code == 403

    def test_viewer_only_denied_on_add_and_change_endpoints(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Staff user with only view permission gets 403 on create, clone, save, validate.
        """
        client, _ = make_staff_client(VIEW_CODENAME)
        rule = RuleEngineRulesFactory(**make_threshold_rule_definition())

        create_resp = post_json(
            client,
            admin_url("workbench_rule_create"),
            {"name": "denied-create"},
        )
        clone_resp = post_json(
            client,
            admin_url("workbench_rule_clone", rule.pk),
            {},
        )
        save_resp = post_json(
            client,
            admin_url("workbench_rule_save", rule.pk),
            {"revision_token": "x"},
        )
        validate_resp = post_json(
            client,
            admin_url("workbench_validate_candidate"),
            {"candidate": make_threshold_rule_definition()},
        )

        assert create_resp.status_code == 403
        assert clone_resp.status_code == 403
        assert save_resp.status_code == 403
        assert validate_resp.status_code == 403

    def test_staff_without_view_permission_gets_403_on_workbench_view(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Staff user without view_ruleenginerules receives HTTP 403 (not 500) on workbench.
        """
        client, _ = make_staff_client()

        response = client.get(admin_url("workbench"), HTTP_HOST=tenant_host)

        assert response.status_code == 403
