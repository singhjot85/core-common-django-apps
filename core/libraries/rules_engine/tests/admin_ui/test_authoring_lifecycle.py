"""
Tests for workbench authoring lifecycle, lossless round-trip, validation,
publish, clone, and retire endpoints.
"""

from __future__ import annotations

from typing import Any

import pytest

from core.libraries.rules_engine.exceptions import RulePermissionError
from core.libraries.rules_engine.factories import RuleEngineRulesFactory
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.permissions import (
    ADD_CODENAME,
    CHANGE_CODENAME,
    VIEW_CODENAME,
)
from core.libraries.rules_engine.tests.admin_ui.conftest import (
    admin_url,
    make_threshold_rule_definition,
    post_json,
)
from core.tests.conftest import tenant_host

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
class TestAuthoringLifecycle:
    """
    Verify draft create, detail, lossless save, revision conflict, and immutability.
    """

    def test_create_get_and_update_draft_lossless_round_trip(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Creating, reading, and saving a draft preserves null vs omitted keys,
        defaults, policies, ordering, and unknown extension fields.
        """
        client, _ = admin_client_all
        definition = make_threshold_rule_definition(threshold=75)
        definition["rule"]["conflict_policy"] = "first_write_win"
        definition["rule"]["x_custom_ext"] = {"note": None, "order": [3, 1, 2]}
        definition["input_schema"]["x_ui_hint"] = "currency"

        create_resp = post_json(
            client,
            admin_url("workbench_rule_create"),
            {
                "name": "lossless-rule",
                "version": "1.0.0",
                "description": "Initial draft",
                **definition,
            },
        )
        assert create_resp.status_code == 201
        created = create_resp.json()["rule"]
        rule_id = created["id"]
        token = created["revision_token"]

        detail_resp = client.get(
            admin_url("workbench_rule_detail", rule_id),
            HTTP_HOST=tenant_host,
        )
        assert detail_resp.status_code == 200
        assert detail_resp.json()["rule"]["revision_token"] == token

        updated_rule = dict(created["rule"])
        updated_rule["x_custom_ext"] = {"note": None, "order": [3, 1, 2], "extra": True}
        save_resp = post_json(
            client,
            admin_url("workbench_rule_save", rule_id),
            {
                "revision_token": token,
                "description": "Updated draft",
                "input_schema": created["input_schema"],
                "output_schema": created["output_schema"],
                "rule": updated_rule,
                "context": {"threshold": 90, "nullable": None},
            },
        )
        saved = save_resp.json()["rule"]

        assert save_resp.status_code == 200
        assert saved["revision_token"] != token
        assert saved["description"] == "Updated draft"
        assert saved["rule"]["conflict_policy"] == "first_write_win"
        assert saved["rule"]["x_custom_ext"] == {
            "note": None,
            "order": [3, 1, 2],
            "extra": True,
        }
        assert "nullable" in saved["context"]
        assert saved["context"]["nullable"] is None
        assert "omitted_key" not in saved["context"]
        assert saved["input_schema"]["x_ui_hint"] == "currency"

    def test_save_with_stale_revision_returns_409(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Saving a draft with a stale revision token fails with HTTP 409.
        """
        client, _ = admin_client_all
        rule = RuleEngineRulesFactory(name="conflict-rule")

        response = post_json(
            client,
            admin_url("workbench_rule_save", rule.pk),
            {"revision_token": "stale-token", "description": "Should fail"},
        )

        assert response.status_code == 409
        assert response.json()["ok"] is False
        assert response.json()["error"]["code"] == "stale_revision_token"

    def test_save_published_or_retired_rule_returns_409(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Attempting to save a published or retired rule fails with HTTP 409.
        """
        client, _ = admin_client_all
        for status in (RuleStatus.PUBLISHED, RuleStatus.RETIRED):
            rule = RuleEngineRulesFactory(status=status)
            detail = client.get(
                admin_url("workbench_rule_detail", rule.pk),
                HTTP_HOST=tenant_host,
            ).json()["rule"]

            response = post_json(
                client,
                admin_url("workbench_rule_save", rule.pk),
                {
                    "revision_token": detail["revision_token"],
                    "description": "Blocked edit",
                },
            )

            assert response.status_code == 409
            assert response.json()["ok"] is False

    def test_invalid_json_and_non_finite_constant_return_400(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Malformed JSON and NaN/Infinity constants are rejected with HTTP 400.
        """
        client, _ = admin_client_all
        for raw_body in ('{"name": "bad", "x": NaN}', "{not valid json"):
            response = client.post(
                admin_url("workbench_rule_create"),
                data=raw_body,
                content_type="application/json",
                HTTP_HOST=tenant_host,
            )
            assert response.status_code == 400
            assert response.json()["ok"] is False


@pytest.mark.django_db
class TestValidationAndCandidate:
    """
    Verify validate_candidate service method and admin validation endpoints.
    """

    def test_validate_candidate_service_returns_rfc6901_issues(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Service validate_candidate validates unsaved DSL without writing DB rows.
        """
        valid_def = make_threshold_rule_definition()
        valid_issues = authoring_service.validate_candidate(
            rule_admin_user,
            rule=valid_def["rule"],
            context=valid_def["context"],
            input_schema=valid_def["input_schema"],
            output_schema=valid_def["output_schema"],
        )
        assert valid_issues == []

        bad_def = make_threshold_rule_definition()
        bad_def["rule"]["initial_state"] = "missing_state"
        bad_issues = authoring_service.validate_candidate(
            rule_admin_user,
            rule=bad_def["rule"],
            context=bad_def["context"],
            input_schema=bad_def["input_schema"],
            output_schema=bad_def["output_schema"],
        )
        assert len(bad_issues) >= 1
        assert bad_issues[0].path.startswith("/")

    def test_validate_candidate_service_denies_without_change_perm(
        self,
        authoring_service: Any,
        make_staff_client: Any,
    ) -> None:
        """
        Service validate_candidate raises RulePermissionError without change perm.
        """
        _, viewer = make_staff_client(VIEW_CODENAME)

        with pytest.raises(RulePermissionError):
            authoring_service.validate_candidate(viewer, rule={})

    @_PRIVATE_ADMIN_XFAIL
    def test_validate_draft_and_candidate_endpoints_return_issues(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Admin validate endpoints return structured valid flag and RFC 6901 issues.
        """
        client, _ = admin_client_all
        bad_def = make_threshold_rule_definition()
        bad_def["rule"]["initial_state"] = "nonexistent"
        draft = RuleEngineRulesFactory(**bad_def)

        saved_resp = post_json(
            client,
            admin_url("workbench_rule_validate", draft.pk),
            {},
        )
        saved_data = saved_resp.json()
        assert saved_resp.status_code == 200
        assert saved_data["valid"] is False
        assert len(saved_data["issues"]) >= 1
        assert saved_data["issues"][0]["path"].startswith("/")

        good_def = make_threshold_rule_definition()
        override_resp = post_json(
            client,
            admin_url("workbench_rule_validate", draft.pk),
            {"candidate": good_def},
        )
        assert override_resp.status_code == 200
        assert override_resp.json()["valid"] is True
        assert override_resp.json()["issues"] == []

        cand_resp = post_json(
            client,
            admin_url("workbench_validate_candidate"),
            {"candidate": bad_def},
        )
        assert cand_resp.status_code == 200
        assert cand_resp.json()["valid"] is False
        assert cand_resp.json()["issues"][0]["path"].startswith("/")


@pytest.mark.django_db
@_PRIVATE_ADMIN_XFAIL
class TestPublishCloneRetire:
    """
    Verify publish, clone, and retire lifecycle endpoints and permissions.
    """

    def test_publish_clone_and_retire_happy_path(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Valid draft publishes, clones to a new draft, and retires cleanly.
        """
        client, _ = admin_client_all
        draft = RuleEngineRulesFactory(**make_threshold_rule_definition())
        detail = client.get(
            admin_url("workbench_rule_detail", draft.pk),
            HTTP_HOST=tenant_host,
        ).json()["rule"]

        pub_resp = post_json(
            client,
            admin_url("workbench_rule_publish", draft.pk),
            {"revision_token": detail["revision_token"]},
        )
        assert pub_resp.status_code == 200
        published = pub_resp.json()["rule"]
        assert published["status"] == RuleStatus.PUBLISHED

        clone_resp = post_json(
            client,
            admin_url("workbench_rule_clone", draft.pk),
            {"bump_type": "minor"},
        )
        assert clone_resp.status_code == 201
        cloned = clone_resp.json()["rule"]
        assert cloned["status"] == RuleStatus.DRAFT
        assert cloned["version"] == "1.1.0"
        assert cloned["id"] != str(draft.pk)

        retire_resp = post_json(
            client,
            admin_url("workbench_rule_retire", draft.pk),
            {"revision_token": published["revision_token"]},
        )
        assert retire_resp.status_code == 200
        assert retire_resp.json()["rule"]["status"] == RuleStatus.RETIRED

    def test_publish_invalid_draft_returns_422_with_issues(
        self,
        admin_client_all: tuple[Any, Any],
    ) -> None:
        """
        Publishing an invalid draft returns HTTP 422 with structured validation issues.
        """
        client, _ = admin_client_all
        bad_def = make_threshold_rule_definition()
        bad_def["rule"]["initial_state"] = "unknown_state"
        draft = RuleEngineRulesFactory(**bad_def)
        detail = client.get(
            admin_url("workbench_rule_detail", draft.pk),
            HTTP_HOST=tenant_host,
        ).json()["rule"]

        response = post_json(
            client,
            admin_url("workbench_rule_publish", draft.pk),
            {"revision_token": detail["revision_token"]},
        )

        assert response.status_code == 422
        assert response.json()["ok"] is False
        assert len(response.json()["error"]["issues"]) >= 1

    def test_publish_and_retire_denied_without_dedicated_perms(
        self,
        make_staff_client: Any,
    ) -> None:
        """
        Users with add/change perms still receive 403 on publish and retire.
        """
        client, _ = make_staff_client(VIEW_CODENAME, ADD_CODENAME, CHANGE_CODENAME)
        draft = RuleEngineRulesFactory(**make_threshold_rule_definition())
        published = RuleEngineRulesFactory(
            status=RuleStatus.PUBLISHED,
            **make_threshold_rule_definition(),
        )
        draft_token = client.get(
            admin_url("workbench_rule_detail", draft.pk),
            HTTP_HOST=tenant_host,
        ).json()["rule"]["revision_token"]
        pub_token = client.get(
            admin_url("workbench_rule_detail", published.pk),
            HTTP_HOST=tenant_host,
        ).json()["rule"]["revision_token"]

        pub_resp = post_json(
            client,
            admin_url("workbench_rule_publish", draft.pk),
            {"revision_token": draft_token},
        )
        retire_resp = post_json(
            client,
            admin_url("workbench_rule_retire", published.pk),
            {"revision_token": pub_token},
        )

        assert pub_resp.status_code == 403
        assert retire_resp.status_code == 403
