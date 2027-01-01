"""
Integration tests for parent issue #35 Reference Fixtures 1, 2, and 3.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.budget import ExecutionLimits
from core.libraries.rules_engine.core.engine import RuleEngine
from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    InputValidationError,
    MutationConflictError,
)
from core.libraries.rules_engine.core.tracing import TraceLevel

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.types import JSONObject


def _fixture_1_schemas() -> tuple[JSONObject, JSONObject, JSONObject]:
    """
    Return input schema, output schema, and static config for Reference Fixture 1.
    """
    input_schema: JSONObject = {
        "type": "object",
        "properties": {
            "values": {"type": "array", "items": {"type": "integer", "minimum": 0}},
            "flagged": {"type": "boolean"},
        },
        "required": ["values", "flagged"],
        "additionalProperties": False,
    }
    output_schema: JSONObject = {
        "type": "object",
        "properties": {
            "total": {"type": "integer"},
            "labels": {"type": "array", "items": {"type": "string"}},
            "requires_review": {"type": "boolean"},
        },
        "required": ["total", "labels", "requires_review"],
        "additionalProperties": False,
    }
    config: JSONObject = {"threshold": 50}
    return input_schema, output_schema, config


def _fixture_1_rule(*, verbatim_fallback: bool) -> JSONObject:
    """
    Build Reference Fixture 1 either verbatim from issue #35 or using state ``next``.
    """
    classify_routing: JSONObject = (
        {
            "transitions": [
                {"when": "len(output.labels) > 0", "next": "review"},
                {"next": "complete"},
            ]
        }
        if verbatim_fallback
        else {
            "transitions": [{"when": "len(output.labels) > 0", "next": "review"}],
            "next": "complete",
        }
    )
    classify_state: JSONObject = {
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
        **classify_routing,
    }
    return {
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
            "classify": classify_state,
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
    }


def _fixture_2_schemas() -> tuple[JSONObject, JSONObject]:
    """
    Return input and output schemas for Reference Fixture 2.
    """
    schema: JSONObject = {
        "type": "object",
        "properties": {"count": {"type": "integer", "minimum": 0}},
        "required": ["count"],
        "additionalProperties": False,
    }
    return schema, copy.deepcopy(schema)


def _fixture_2_rule(*, verbatim_fallback: bool) -> JSONObject:
    """
    Build Reference Fixture 2 either verbatim from issue #35 or using state ``next``.
    """
    routing: JSONObject = (
        {
            "transitions": [
                {"when": "output.count < input.count", "next": "loop"},
                {"next": "complete"},
            ]
        }
        if verbatim_fallback
        else {
            "transitions": [{"when": "output.count < input.count", "next": "loop"}],
            "next": "complete",
        }
    )
    return {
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
                **routing,
            },
            "complete": {"terminal": True},
        },
    }


def _fixture_3_rule(*, strategy: str, conflict_policy: str) -> JSONObject:
    """
    Build Reference Fixture 3 with configurable strategy and conflict policy.
    """
    return {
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
                            {"action": "set", "target": "output.result", "value": "A"}
                        ],
                    },
                    {
                        "id": "write_b",
                        "priority": 50,
                        "then": [
                            {"action": "set", "target": "output.result", "value": "B"}
                        ],
                    },
                ],
                "terminal": True,
            }
        },
    }


class TestReferenceFixture1:
    """
    Verify multi-state evaluation fixture from parent issue #35.
    """

    @pytest.mark.parametrize(
        ("payload", "expected_output", "expected_path"),
        [
            (
                {"values": [30, 40], "flagged": True},
                {"total": 70, "labels": ["high", "flagged"], "requires_review": True},
                ("initialize", "classify", "review", "complete"),
            ),
            (
                {"values": [50], "flagged": False},
                {"total": 50, "labels": [], "requires_review": False},
                ("initialize", "classify", "complete"),
            ),
            (
                {"values": [1], "flagged": True},
                {"total": 1, "labels": ["flagged"], "requires_review": True},
                ("initialize", "classify", "review", "complete"),
            ),
        ],
    )
    def test_valid_payload_matches_expected_output_and_path(
        self,
        payload: JSONObject,
        expected_output: JSONObject,
        expected_path: tuple[str, ...],
    ) -> None:
        """
        Multi-state fixture produces expected outputs and visited state paths.
        """
        engine = RuleEngine()
        input_schema, output_schema, config = _fixture_1_schemas()
        compiled = engine.compile(
            rule=_fixture_1_rule(verbatim_fallback=False),
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
        )

        result = engine.run(compiled, payload, trace_level=TraceLevel.BASIC)

        assert result.output == expected_output
        assert result.final_state == "complete"
        assert result.states_visited == expected_path
        assert result.trace_truncated is False

    def test_invalid_input_fails_before_entering_any_state(self) -> None:
        """
        Invalid fixture input raises InputValidationError with zero states visited.
        """
        engine = RuleEngine()
        input_schema, output_schema, config = _fixture_1_schemas()
        compiled = engine.compile(
            rule=_fixture_1_rule(verbatim_fallback=False),
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
        )

        with pytest.raises(InputValidationError) as exc_info:
            engine.run(compiled, {"values": ["30"]}, trace_level=TraceLevel.BASIC)

        assert exc_info.value.details is not None
        assert exc_info.value.details["states_visited"] == []

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "validation/dsl.py and compiler.py require 'when' on every transitions "
            "entry instead of supporting issue #35 unconditional fallback "
            "{'next': 'complete'}."
        ),
    )
    def test_verbatim_issue_35_fixture_1_compiles_and_runs(self) -> None:
        """
        Verbatim issue #35 Fixture 1 with trailing {'next': 'complete'} compiles and runs.
        """
        engine = RuleEngine()
        input_schema, output_schema, config = _fixture_1_schemas()

        result = engine.execute(
            rule=_fixture_1_rule(verbatim_fallback=True),
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
            payload={"values": [30, 40], "flagged": True},
        )

        assert result.output == {
            "total": 70,
            "labels": ["high", "flagged"],
            "requires_review": True,
        }


class TestReferenceFixture2:
    """
    Verify bounded cyclic workflow fixture from parent issue #35.
    """

    @pytest.mark.parametrize(
        ("count", "expected_path", "expected_mutations"),
        [
            (3, ("loop", "loop", "loop", "complete"), 3),
            (0, ("loop", "complete"), 0),
        ],
    )
    def test_cyclic_fixture_terminates_with_expected_visits(
        self,
        count: int,
        expected_path: tuple[str, ...],
        expected_mutations: int,
    ) -> None:
        """
        Cyclic fixture visits loop once for count=0 and three times for count=3.
        """
        engine = RuleEngine()
        input_schema, output_schema = _fixture_2_schemas()
        compiled = engine.compile(
            rule=_fixture_2_rule(verbatim_fallback=False),
            config={},
            input_schema=input_schema,
            output_schema=output_schema,
        )

        result = engine.run(compiled, {"count": count})

        assert result.output == {"count": count}
        assert result.states_visited == expected_path
        assert result.counters["mutations"] == expected_mutations

    def test_large_count_raises_budget_error_without_partial_output(self) -> None:
        """
        Cyclic fixture exceeding max_state_visits raises ExecutionLimitExceeded.
        """
        engine = RuleEngine(hard_limits=ExecutionLimits(max_state_visits=5))
        input_schema, output_schema = _fixture_2_schemas()
        compiled = engine.compile(
            rule=_fixture_2_rule(verbatim_fallback=False),
            config={},
            input_schema=input_schema,
            output_schema=output_schema,
        )

        with pytest.raises(ExecutionLimitExceeded) as exc_info:
            engine.run(compiled, {"count": 100}, trace_level=TraceLevel.BASIC)

        assert exc_info.value.code == "limit_exceeded_state_visits"
        assert exc_info.value.details is not None
        assert len(exc_info.value.details["states_visited"]) == 5
        assert "output" not in exc_info.value.details

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "validation/dsl.py and compiler.py require 'when' on every transitions "
            "entry instead of supporting issue #35 unconditional fallback "
            "{'next': 'complete'}."
        ),
    )
    def test_verbatim_issue_35_fixture_2_compiles_and_runs(self) -> None:
        """
        Verbatim issue #35 Fixture 2 with trailing {'next': 'complete'} compiles and runs.
        """
        engine = RuleEngine()
        input_schema, output_schema = _fixture_2_schemas()

        result = engine.execute(
            rule=_fixture_2_rule(verbatim_fallback=True),
            config={},
            input_schema=input_schema,
            output_schema=output_schema,
            payload={"count": 3},
        )

        assert result.output == {"count": 3}


class TestReferenceFixture3:
    """
    Verify conflict precedence vs inference strategy fixture from parent issue #35.
    """

    @pytest.mark.parametrize(
        ("strategy", "conflict_policy", "expected"),
        [
            ("sequential", "last_write_win", "B"),
            ("first_match", "last_write_win", "A"),
            ("sequential", "first_write_win", "A"),
        ],
    )
    def test_strategy_and_conflict_policy_produce_expected_result(
        self,
        strategy: str,
        conflict_policy: str,
        expected: str,
    ) -> None:
        """
        Fixture 3 separates priority order from conflict outcome precedence.
        """
        engine = RuleEngine()
        schema: JSONObject = {
            "type": "object",
            "properties": {"result": {"type": "string"}},
            "required": ["result"],
            "additionalProperties": False,
        }

        result = engine.execute(
            rule=_fixture_3_rule(strategy=strategy, conflict_policy=conflict_policy),
            config={},
            input_schema={"type": "object"},
            output_schema=schema,
            payload={},
        )

        assert result.output == {"result": expected}

    def test_sequential_raise_on_conflict_rejects_second_write(self) -> None:
        """
        Fixture 3 with sequential and raise_on_conflict raises MutationConflictError.
        """
        engine = RuleEngine()

        with pytest.raises(MutationConflictError) as exc_info:
            engine.execute(
                rule=_fixture_3_rule(
                    strategy="sequential",
                    conflict_policy="raise_on_conflict",
                ),
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                payload={},
            )

        assert exc_info.value.code == "mutation_conflict"
