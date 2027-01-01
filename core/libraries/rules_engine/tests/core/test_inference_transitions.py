"""
Unit tests for inference strategies, transition policies, cycles, and budgets.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.budget import (
    BUDGET_ACTIONS_EXECUTED,
    BUDGET_STATE_VISITS,
    ExecutionBudget,
    ExecutionLimits,
    ExecutionLimitsOverride,
)
from core.libraries.rules_engine.core.engine import RuleEngine
from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    ExpressionEvaluationError,
    InputValidationError,
    InvalidDefinitionError,
    OutputValidationError,
    TransitionResolutionError,
)
from core.libraries.rules_engine.core.inference import (
    BaseInferenceStrategy,
    build_default_inference_registry,
)
from core.libraries.rules_engine.core.registries import ComponentMetadata
from core.libraries.rules_engine.core.transitions import (
    BaseTransitionPolicy,
    build_default_transition_registry,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.compiler import CompiledState
    from core.libraries.rules_engine.core.context import ExecutionContext
    from core.libraries.rules_engine.core.types import (
        JSONObject,
        JSONValue,
        ValidationIssue,
    )


class TestInferenceStrategies:
    """
    Verify sequential, first_match, priority ordering, ties, and conditions.
    """

    def test_sequential_applies_all_matches_with_immediate_visibility_and_ties(
        self,
    ) -> None:
        """
        Sequential runs all matching rules in stable descending priority order.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "score",
            "defaults": {"facts": {"n": 0}, "output": {"log": []}},
            "states": {
                "score": {
                    "strategy": "sequential",
                    "rules": [
                        {
                            "id": "low",
                            "priority": 10,
                            "when": "facts.n == 2",
                            "then": [
                                {
                                    "action": "append",
                                    "target": "output.log",
                                    "value": "low",
                                }
                            ],
                        },
                        {
                            "id": "tie_first",
                            "priority": 50,
                            "then": [
                                {
                                    "action": "increment",
                                    "target": "facts.n",
                                    "value": 1,
                                },
                                {
                                    "action": "append",
                                    "target": "output.log",
                                    "value": "tie_first",
                                },
                            ],
                        },
                        {
                            "id": "tie_second",
                            "priority": 50,
                            "when": "facts.n == 1",
                            "then": [
                                {
                                    "action": "increment",
                                    "target": "facts.n",
                                    "value": 1,
                                },
                                {
                                    "action": "append",
                                    "target": "output.log",
                                    "value": "tie_second",
                                },
                            ],
                        },
                    ],
                    "terminal": True,
                }
            },
        }

        result = engine.execute(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload={},
        )

        assert result.output == {"log": ["tie_first", "tie_second", "low"]}
        assert result.counters["rules_evaluated"] == 3

    def test_first_match_stops_after_first_match_and_allows_zero_matches(self) -> None:
        """
        First-match stops immediately on match and succeeds when zero rules match.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "pick",
            "defaults": {"output": {}},
            "states": {
                "pick": {
                    "strategy": "first_match",
                    "rules": [
                        {
                            "id": "r1",
                            "priority": 20,
                            "when": "input.x > 10",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.pick",
                                    "value": "high",
                                }
                            ],
                        },
                        {
                            "id": "r2",
                            "priority": 10,
                            "when": "input.x > 0",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.pick",
                                    "value": "pos",
                                }
                            ],
                        },
                    ],
                    "terminal": True,
                }
            },
        }
        compiled = engine.compile(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        matched = engine.run(compiled, {"x": 20})
        none_matched = engine.run(compiled, {"x": -1})

        assert matched.output == {"pick": "high"}
        assert matched.counters["rules_evaluated"] == 1
        assert none_matched.output == {}
        assert none_matched.counters["rules_evaluated"] == 2

    @pytest.mark.parametrize("expr", ["1", "'yes'", "None", "[1]"])
    def test_non_boolean_condition_raises_expression_evaluation_error(
        self,
        expr: str,
    ) -> None:
        """
        Non-boolean WHEN results fail loudly instead of coercing to False.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "s",
            "states": {
                "s": {
                    "rules": [
                        {
                            "id": "bad_cond",
                            "when": expr,
                            "then": [
                                {"action": "set", "target": "output.x", "value": 1}
                            ],
                        }
                    ],
                    "terminal": True,
                }
            },
        }

        with pytest.raises(ExpressionEvaluationError) as exc_info:
            engine.execute(
                rule=rule,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                payload={},
            )

        assert exc_info.value.code == "non_boolean_condition"


class TestTransitionsAndSchemas:
    """
    Verify ordered_first_match transitions, fallback behavior, and output checks.
    """

    @pytest.mark.parametrize(
        ("score", "expected_state"),
        [
            (95, "gold"),
            (75, "silver"),
            (10, "bronze"),
        ],
    )
    def test_ordered_first_match_selects_first_true_or_fallback_next(
        self,
        score: int,
        expected_state: str,
    ) -> None:
        """
        Conditional transitions evaluate in declaration order before fallback next.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "route",
            "states": {
                "route": {
                    "transitions": [
                        {"when": "input.score >= 90", "next": "gold"},
                        {"when": "input.score >= 70", "next": "silver"},
                    ],
                    "next": "bronze",
                },
                "gold": {"terminal": True},
                "silver": {"terminal": True},
                "bronze": {"terminal": True},
            },
        }

        result = engine.execute(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload={"score": score},
        )

        assert result.final_state == expected_state
        compiled = engine.compile(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        policy = build_default_transition_registry().resolve("ordered_first_match")
        assert policy.destinations(compiled.states["route"]) == (
            "gold",
            "silver",
            "bronze",
        )

    def test_no_matching_transition_without_fallback_raises_error(self) -> None:
        """
        Missing matching transition without fallback raises TransitionResolutionError.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "route",
            "states": {
                "route": {
                    "transitions": [{"when": "input.score >= 90", "next": "done"}]
                },
                "done": {"terminal": True},
            },
        }

        with pytest.raises(TransitionResolutionError) as exc_info:
            engine.execute(
                rule=rule,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                payload={"score": 10},
            )

        assert exc_info.value.code == "no_matching_transition"

    @pytest.mark.xfail(
        strict=True,
        reason=(
            "validation/dsl.py does not accept unconditional fallback entries "
            "{'next': '...'} inside transitions or reject non-last fallback placement."
        ),
    )
    def test_unconditional_fallback_placement_inside_transitions(self) -> None:
        """
        Issue #35/#93 accepts unconditional fallback last and rejects it earlier.
        """
        engine = RuleEngine()
        non_last: JSONObject = {
            "dsl_version": 1,
            "initial_state": "route",
            "states": {
                "route": {
                    "transitions": [
                        {"next": "done"},
                        {"when": "input.flag", "next": "done"},
                    ]
                },
                "done": {"terminal": True},
            },
        }
        assert engine.validate_definition(
            rule=non_last,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        last_fallback: JSONObject = {
            "dsl_version": 1,
            "initial_state": "route",
            "states": {
                "route": {
                    "transitions": [
                        {"when": "input.flag", "next": "done"},
                        {"next": "done"},
                    ]
                },
                "done": {"terminal": True},
            },
        }
        assert (
            engine.validate_definition(
                rule=last_fallback,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
            == []
        )

    def test_terminal_output_schema_failure_and_non_object_payload(self) -> None:
        """
        Terminal state validates output schema and non-dict payload fails before entry.
        """
        engine = RuleEngine()
        compiled = engine.compile(
            rule={
                "dsl_version": 1,
                "initial_state": "done",
                "states": {"done": {"terminal": True}},
            },
            config={},
            input_schema={"type": "object"},
            output_schema={
                "type": "object",
                "properties": {"required_key": {"type": "string"}},
                "required": ["required_key"],
            },
        )

        with pytest.raises(OutputValidationError):
            engine.run(compiled, {})
        with pytest.raises(InputValidationError) as in_exc:
            engine.run(compiled, ["not", "object"])  # type: ignore[arg-type]
        assert in_exc.value.code == "invalid_input_type"
        assert in_exc.value.details is not None
        assert in_exc.value.details["states_visited"] == []

    def test_custom_inference_strategy_and_transition_policy_hooks_run(self) -> None:
        """
        Custom inference strategy and transition policy validate and drive execution.
        """
        seen_hooks: list[str] = []

        class CustomStrategy(BaseInferenceStrategy):
            """
            Record validation and run no rules.
            """

            def validate(
                self,
                state_name: str,
                state_def: Mapping[str, JSONValue],
                *,
                path: str,
            ) -> list[ValidationIssue]:
                """
                Record validation call.
                """
                seen_hooks.append(f"infer:{state_name}")
                return []

            def execute(self, state: CompiledState, context: ExecutionContext) -> None:
                """
                Record execution without modifying memory.
                """
                seen_hooks.append(f"run:{state.name}")

        class CustomTransition(BaseTransitionPolicy):
            """
            Always jump to the declared state next_state.
            """

            def validate(
                self,
                state_name: str,
                state_def: Mapping[str, JSONValue],
                *,
                path: str,
            ) -> list[ValidationIssue]:
                """
                Record transition validation call.
                """
                seen_hooks.append(f"trans:{state_name}")
                return []

            def destinations(self, state: CompiledState) -> tuple[str, ...]:
                """
                Return declared next_state tuple.
                """
                return () if state.next_state is None else (state.next_state,)

            def resolve(self, state: CompiledState, context: ExecutionContext) -> str:
                """
                Return declared next_state unconditionally.
                """
                assert state.next_state is not None
                return state.next_state

        infer_reg = build_default_inference_registry(freeze=False)
        infer_reg.register(
            "noop",
            CustomStrategy(),
            metadata=ComponentMetadata(
                kind="inference_strategy",
                id="noop",
                label="Noop",
                description="Runs nothing.",
                parameter_schema={"type": "object"},
                capabilities={},
            ),
        )
        infer_reg.freeze()

        trans_reg = build_default_transition_registry(freeze=False)
        trans_reg.register(
            "always_next",
            CustomTransition(),
            metadata=ComponentMetadata(
                kind="transition_policy",
                id="always_next",
                label="Always Next",
                description="Always picks next.",
                parameter_schema={"type": "object"},
                capabilities={},
            ),
        )
        trans_reg.freeze()

        engine = RuleEngine(inference_registry=infer_reg, transition_registry=trans_reg)
        result = engine.execute(
            rule={
                "dsl_version": 1,
                "initial_state": "s1",
                "states": {
                    "s1": {
                        "strategy": "noop",
                        "transition_policy": "always_next",
                        "next": "s2",
                    },
                    "s2": {"terminal": True},
                },
            },
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload={},
        )

        assert result.final_state == "s2"
        assert "infer:s1" in seen_hooks
        assert "trans:s1" in seen_hooks
        assert "run:s1" in seen_hooks


class TestBudgetsAndLimitOverrides:
    """
    Verify exact budget boundaries, clock checks, and tightening-only overrides.
    """

    @pytest.mark.parametrize(
        ("limit_field", "limit_value", "expected_code"),
        [
            ("max_state_visits", 2, "limit_exceeded_state_visits"),
            ("max_rules_evaluated", 2, "limit_exceeded_rules_evaluated"),
            ("max_actions_executed", 2, "limit_exceeded_actions_executed"),
            ("max_transitions_evaluated", 3, "limit_exceeded_transitions_evaluated"),
            ("max_mutations", 2, "limit_exceeded_mutations"),
            ("max_collection_items", 2, "limit_exceeded_collection_items"),
        ],
    )
    def test_exact_budget_boundary_exceeds_on_next_step(
        self,
        limit_field: str,
        limit_value: int,
        expected_code: str,
    ) -> None:
        """
        Exceeding each runtime budget counter by one raises ExecutionLimitExceeded.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "loop",
            "defaults": {"output": {"count": 0, "items": []}},
            "states": {
                "loop": {
                    "rules": [
                        {
                            "id": "step",
                            "when": "output.count < 3",
                            "then": [
                                {
                                    "action": "append",
                                    "target": "output.items",
                                    "value": 1,
                                }
                            ]
                            if limit_field == "max_collection_items"
                            else [
                                {
                                    "action": "increment",
                                    "target": "output.count",
                                    "value": 1,
                                }
                            ],
                        }
                    ],
                    "transitions": [
                        {"when": "len(output.items) < 3", "next": "loop"}
                        if limit_field == "max_collection_items"
                        else {"when": "output.count < 3", "next": "loop"}
                    ],
                    "next": "done",
                },
                "done": {"terminal": True},
            },
        }
        compiled = engine.compile(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        with pytest.raises(ExecutionLimitExceeded) as exc_info:
            engine.run(
                compiled,
                {},
                limits=ExecutionLimitsOverride(**{limit_field: limit_value}),  # type: ignore[arg-type]
            )

        assert exc_info.value.code == expected_code

    def test_tightening_override_succeeds_and_loosening_fails_at_runtime(self) -> None:
        """
        Per-run limits tighten compiled caps and reject attempts to loosen them.
        """
        engine = RuleEngine(hard_limits=ExecutionLimits(max_state_visits=5))
        compiled = engine.compile(
            rule={
                "dsl_version": 1,
                "initial_state": "start",
                "limits": {"max_state_visits": 3},
                "states": {
                    "start": {"next": "done"},
                    "done": {"terminal": True},
                },
            },
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        ok = engine.run(compiled, {}, limits={"max_state_visits": 2})
        assert ok.final_state == "done"

        with pytest.raises(InvalidDefinitionError) as exc_info:
            engine.run(compiled, {}, limits={"max_state_visits": 4})
        assert exc_info.value.code == "limit_override_loosens_cap"

    def test_execution_budget_clock_and_invalid_consume_guards(self) -> None:
        """
        ExecutionBudget enforces wall-clock deadlines and rejects bad consume args.
        """
        ticks = iter([0.0, 0.005, 0.02])
        budget = ExecutionBudget(
            ExecutionLimits(max_execution_ms=10),
            clock=lambda: next(ticks),
        )
        budget.checkpoint()
        with pytest.raises(ExecutionLimitExceeded) as time_exc:
            budget.checkpoint()
        assert time_exc.value.code == "limit_exceeded_time"

        budget.consume(BUDGET_STATE_VISITS, 1)
        budget.consume(BUDGET_ACTIONS_EXECUTED, 0)
        assert budget.snapshot()[BUDGET_STATE_VISITS] == 1

        with pytest.raises(ExecutionLimitExceeded) as bad_amt:
            budget.consume(BUDGET_STATE_VISITS, -1)
        assert bad_amt.value.code == "invalid_budget_amount"

        with pytest.raises(ExecutionLimitExceeded) as bool_amt:
            budget.consume(BUDGET_STATE_VISITS, True)  # type: ignore[arg-type]
        assert bool_amt.value.code == "invalid_budget_amount"

        with pytest.raises(ExecutionLimitExceeded) as bad_name:
            budget.consume("unknown_counter", 1)
        assert bad_name.value.code == "unknown_budget_counter"
