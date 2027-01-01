"""
Tests for ``RuleAuthoringService.dry_run`` tracing, bounds, and Reference Fixtures 1, 2, 3.
"""

from __future__ import annotations

from typing import Any

import pytest

from core.apps.users.factories import UserFactory
from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    RuleEngineError,
)
from core.libraries.rules_engine.core.tracing.collector import TraceLevel
from core.libraries.rules_engine.exceptions import (
    RulePayloadLimitError,
    RulePermissionError,
)
from core.libraries.rules_engine.models_abstract import RuleStatus
from core.libraries.rules_engine.permissions import EVALUATE_CODENAME
from core.libraries.rules_engine.tests.django.conftest import (
    make_reference_fixture_1,
    make_reference_fixture_2,
    make_reference_fixture_3,
    make_threshold_rule_definition,
)


@pytest.mark.django_db
class TestDryRunAndTrace:
    """
    Verify draft/candidate dry-run parity, bounded traces, failure traces, and byte limits.
    """

    def test_dry_run_draft_and_candidate_match_production_without_db_mutation(
        self,
        authoring_service: Any,
        engine_service: Any,
        fresh_cache: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Dry-run produces identical output to execute(), bypasses cache, and leaves draft untouched.
        """
        defn = make_threshold_rule_definition(threshold=50)
        draft = authoring_service.create_draft(
            rule_admin_user, name="dry-rule", version="1.0.0", **defn
        )

        draft_res = authoring_service.dry_run(
            rule_admin_user,
            {"amount": 40},
            rule_id=draft.pk,
            trace_level=TraceLevel.BASIC,
        )
        candidate_res = authoring_service.dry_run(
            rule_admin_user,
            {"amount": 40},
            candidate=defn,
            trace_level=TraceLevel.DEBUG,
        )

        assert fresh_cache.stats()["size"] == 0
        draft.refresh_from_db()
        assert draft.status == RuleStatus.DRAFT
        assert draft_res["rule_response"] == {"approved": True, "threshold_used": 50}
        assert candidate_res["rule_response"] == draft_res["rule_response"]
        assert draft_res["trace"]
        assert len(candidate_res["trace"]) >= len(draft_res["trace"])

        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )
        prod_res = engine_service.execute("dry-rule", {"amount": 40})
        assert prod_res["rule_response"] == draft_res["rule_response"]

    def test_dry_run_failure_preserves_trace_in_exception_details(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Failing cyclic dry-run preserves diagnostic trace inside ExecutionLimitExceeded.details.
        """
        defn = make_reference_fixture_2()
        with pytest.raises(ExecutionLimitExceeded) as exc_info:
            authoring_service.dry_run(
                rule_admin_user,
                {"count": 100},
                candidate=defn,
                limits={"max_state_visits": 4},
                trace_level=TraceLevel.BASIC,
            )

        assert exc_info.value.details is not None
        assert len(exc_info.value.details["states_visited"]) == 4
        assert exc_info.value.details.get("trace")

    def test_dry_run_enforces_debug_permission_and_argument_exclusivity(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
        grant_perms: Any,
    ) -> None:
        """
        Trace levels above OFF require debug_rule permission, and exactly one target must be given.
        """
        eval_only = grant_perms(UserFactory(is_active=True), EVALUATE_CODENAME)
        defn = make_threshold_rule_definition(threshold=50)

        with pytest.raises(RulePermissionError):
            authoring_service.dry_run(
                eval_only,
                {"amount": 10},
                candidate=defn,
                trace_level=TraceLevel.BASIC,
            )

        ok = authoring_service.dry_run(
            eval_only,
            {"amount": 10},
            candidate=defn,
            trace_level=TraceLevel.OFF,
        )
        assert ok["trace"] == []

        with pytest.raises(ValueError, match="exactly one"):
            authoring_service.dry_run(rule_admin_user, {"amount": 10})

    def test_dry_run_enforces_payload_and_snapshot_size_caps(
        self,
        authoring_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Oversized dry-run payloads and candidate snapshots raise RulePayloadLimitError.
        """
        defn = make_threshold_rule_definition(threshold=50)
        with pytest.raises(RulePayloadLimitError):
            authoring_service.dry_run(
                rule_admin_user,
                {"amount": 10, "blob": "x" * 200_000},
                candidate=defn,
                trace_level=TraceLevel.OFF,
            )

        huge_candidate = make_threshold_rule_definition(threshold=50)
        huge_candidate["context"] = {"pad": "y" * 600_000}
        with pytest.raises(RulePayloadLimitError):
            authoring_service.dry_run(
                rule_admin_user,
                {"amount": 10},
                candidate=huge_candidate,
                trace_level=TraceLevel.OFF,
            )


@pytest.mark.django_db
class TestSharedReferenceFixturesIntegration:
    """
    End-to-end integration tests for parent issue #35 Reference Fixtures 1, 2, and 3.
    """

    def test_reference_fixture_1_end_to_end(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Fixture 1 round-trips through create_draft -> publish -> execute / execute_rule.
        """
        defn = make_reference_fixture_1()
        draft = authoring_service.create_draft(
            rule_admin_user, name="fixture-1", version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        envelope = engine_service.execute(
            "fixture-1", {"values": [30, 40], "flagged": True}
        )
        direct = engine_service.execute_rule(
            "fixture-1", {"values": [50], "flagged": False}
        )

        assert envelope["rule_response"] == {
            "total": 70,
            "labels": ["high", "flagged"],
            "requires_review": True,
        }
        assert direct == {
            "total": 50,
            "labels": [],
            "requires_review": False,
        }

    def test_reference_fixture_2_end_to_end(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Cyclic Fixture 2 runs through Django persistence and enforces tightening-only limits.
        """
        defn = make_reference_fixture_2()
        draft = authoring_service.create_draft(
            rule_admin_user, name="fixture-2", version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        assert engine_service.execute_rule("fixture-2", {"count": 3}) == {"count": 3}
        with pytest.raises(ExecutionLimitExceeded):
            engine_service.execute(
                "fixture-2", {"count": 50}, limits={"max_state_visits": 5}
            )

    @pytest.mark.parametrize(
        ("strategy", "conflict_policy", "expected"),
        [
            ("sequential", "last_write_win", "B"),
            ("first_match", "last_write_win", "A"),
            ("sequential", "first_write_win", "A"),
        ],
    )
    def test_reference_fixture_3_end_to_end(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
        strategy: str,
        conflict_policy: str,
        expected: str,
    ) -> None:
        """
        Fixture 3 strategy and conflict policy combinations execute identically through Django.
        """
        name = f"fixture-3-{strategy}-{conflict_policy}"
        defn = make_reference_fixture_3(
            strategy=strategy,
            conflict_policy=conflict_policy,
        )
        draft = authoring_service.create_draft(
            rule_admin_user, name=name, version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        assert engine_service.execute_rule(name, {}) == {"result": expected}

    def test_reference_fixture_3_raise_on_conflict_end_to_end(
        self,
        authoring_service: Any,
        engine_service: Any,
        rule_admin_user: Any,
    ) -> None:
        """
        Fixture 3 with sequential + raise_on_conflict raises RuleEngineError through execute().
        """
        defn = make_reference_fixture_3(
            strategy="sequential",
            conflict_policy="raise_on_conflict",
        )
        draft = authoring_service.create_draft(
            rule_admin_user, name="fixture-3-raise", version="1.0.0", **defn
        )
        authoring_service.publish(
            rule_admin_user,
            draft.pk,
            revision_token=authoring_service.revision_token(draft),
        )

        with pytest.raises(RuleEngineError) as exc_info:
            engine_service.execute("fixture-3-raise", {})

        assert exc_info.value.code == "mutation_conflict"
