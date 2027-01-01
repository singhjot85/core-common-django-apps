"""
Tests for Django Admin workbench entry points, metadata, and rule catalog API.
"""

from __future__ import annotations

from typing import Any

import pytest
from django_tenants.utils import schema_context

from core.libraries.rules_engine.factories import RuleEngineRulesFactory
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.permissions import (
    ADD_CODENAME,
    VIEW_CODENAME,
)
from core.libraries.rules_engine.tests.admin_ui.conftest import (
    admin_url,
    extract_workbench_config,
)
from core.tests.conftest import other_tenant_host, other_tenant_schema_name, tenant_host

_PRIVATE_ADMIN_XFAIL = pytest.mark.xfail(
    strict=True,
    reason=(
        "RuleEngineRulesAdmin is registered on default admin.site instead of "
        "private_admin_site, and admin.py/admin_views.py/workbench.html hardcode "
        "the 'admin:' URL namespace."
    ),
)


@pytest.mark.django_db
@_PRIVATE_ADMIN_XFAIL
class TestAdminEntryPoints:
    """
    Verify changelist, change-form, and workbench HTML entry points.
    """

    def test_changelist_renders_workbench_button_and_row_link(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Changelist includes the Rule Workbench button and per-row Workbench link.
        """
        client, _ = admin_client_all
        rule = RuleEngineRulesFactory(name="entry-rule")

        response = client.get(admin_url("changelist"), HTTP_HOST=tenant_host)
        html = response.content.decode("utf-8")

        assert response.status_code == 200
        assert "Rule Workbench" in html
        assert admin_url("workbench") in html
        assert f"?rule_id={rule.pk}" in html

    def test_change_form_renders_open_in_workbench_link(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Change form includes an Open in Workbench link focused on the rule ID.
        """
        client, _ = admin_client_all
        rule = RuleEngineRulesFactory(name="change-form-rule")

        response = client.get(
            admin_url("change", rule.pk),
            HTTP_HOST=tenant_host,
        )
        html = response.content.decode("utf-8")

        assert response.status_code == 200
        assert "Open in Workbench" in html
        assert f"{admin_url('workbench')}?rule_id={rule.pk}" in html

    def test_workbench_html_embeds_capabilities_and_urls(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Workbench shell embeds accurate capability flags and endpoint URLs.
        """
        client, _ = make_staff_client(VIEW_CODENAME, ADD_CODENAME)
        rule = RuleEngineRulesFactory(name="focus-rule")

        response = client.get(
            f"{admin_url('workbench')}?rule_id={rule.pk}",
            HTTP_HOST=tenant_host,
        )
        config = extract_workbench_config(response.content.decode("utf-8"))

        assert response.status_code == 200
        assert config["initialRuleId"] == str(rule.pk)
        assert config["capabilities"]["view"] is True
        assert config["capabilities"]["add"] is True
        assert config["capabilities"]["change"] is False
        assert config["capabilities"]["publish_rule"] is False
        assert config["urls"]["metadata"] == admin_url("workbench_metadata")
        assert config["urls"]["rules"] == admin_url("workbench_rules")
        assert config["urls"]["create"] == admin_url("workbench_rule_create")
        assert config["urls"]["validateCandidate"] == admin_url(
            "workbench_validate_candidate"
        )
        assert config["urls"]["dryRunCandidate"] == admin_url(
            "workbench_dry_run_candidate"
        )


@pytest.mark.django_db
@_PRIVATE_ADMIN_XFAIL
class TestMetadataAndCatalog:
    """
    Verify metadata discovery, filtering, numeric ordering, and tenant isolation.
    """

    def test_metadata_returns_components_and_capabilities(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Metadata endpoint returns registered components, capability flags, and limits.
        """
        client, _ = admin_client_all

        response = client.get(
            admin_url("workbench_metadata"),
            HTTP_HOST=tenant_host,
        )
        data = response.json()

        assert response.status_code == 200
        assert data["ok"] is True
        assert "actions" in data["components"]
        assert "functions" in data["components"]
        assert "strategies" in data["components"]
        assert "conflict_policies" in data["components"]
        assert all(data["capabilities"].values())
        assert data["limits"]["max_snapshot_bytes"] > 0
        assert data["limits"]["max_dry_run_payload_bytes"] > 0

    def test_catalog_orders_versions_numerically_and_filters(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Catalog orders semver numerically (1.10.0 > 1.2.0 > 1.0.0) and supports filters.
        """
        client, _ = admin_client_all
        RuleEngineRulesFactory(
            name="pricing",
            version="1.0.0",
            version_major=1,
            version_minor=0,
            version_patch=0,
            status=RuleStatus.PUBLISHED,
        )
        RuleEngineRulesFactory(
            name="pricing",
            version="1.2.0",
            version_major=1,
            version_minor=2,
            version_patch=0,
            status=RuleStatus.PUBLISHED,
        )
        RuleEngineRulesFactory(
            name="pricing",
            version="1.10.0",
            version_major=1,
            version_minor=10,
            version_patch=0,
            status=RuleStatus.DRAFT,
        )
        RuleEngineRulesFactory(name="other-rule", version="1.0.0")

        response = client.get(
            f"{admin_url('workbench_rules')}?q=pricing",
            HTTP_HOST=tenant_host,
        )
        data = response.json()

        assert response.status_code == 200
        assert len(data["catalog"]) == 1
        entry = data["catalog"][0]
        assert entry["name"] == "pricing"
        assert [v["version"] for v in entry["versions"]] == [
            "1.10.0",
            "1.2.0",
            "1.0.0",
        ]
        assert entry["latest"]["version"] == "1.10.0"
        assert entry["latest_published"]["version"] == "1.2.0"

        status_resp = client.get(
            f"{admin_url('workbench_rules')}?q=pricing&status=draft",
            HTTP_HOST=tenant_host,
        )
        assert [r["version"] for r in status_resp.json()["rules"]] == ["1.10.0"]

    def test_catalog_excludes_other_tenant_rules(
        self,
        admin_client_all: tuple[Any, Any],
        second_tenant: Any,
    ) -> None:
        """
        Catalog listing only returns rules belonging to the request tenant schema.
        """
        client, _ = admin_client_all
        RuleEngineRulesFactory(name="tenant-a-only")
        with schema_context(other_tenant_schema_name):
            RuleEngineRulesFactory(name="tenant-b-only")

        response_a = client.get(
            admin_url("workbench_rules"),
            HTTP_HOST=tenant_host,
        )
        response_b = client.get(
            admin_url("workbench_rules"),
            HTTP_HOST=other_tenant_host,
        )

        names_a = {entry["name"] for entry in response_a.json()["catalog"]}
        names_b = {entry["name"] for entry in response_b.json()["catalog"]}
        assert "tenant-a-only" in names_a
        assert "tenant-b-only" not in names_a
        assert "tenant-b-only" in names_b
        assert "tenant-a-only" not in names_b
