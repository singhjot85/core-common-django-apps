"""
Unit tests for all 8 built-in actions, custom actions, mutations, and conflicts.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.actions import (
    BaseAction,
    CompiledAction,
    build_default_action_registry,
    resolve_action_value,
    validate_allowed_keys,
    validate_mutable_target,
    validate_value_or_expression,
)
from core.libraries.rules_engine.core.budget import ExecutionBudget, ExecutionLimits
from core.libraries.rules_engine.core.conflicts import (
    MISSING,
    BaseConflictPolicy,
    Mutation,
    MutationDecision,
    build_default_conflict_policy_registry,
    paths_overlap,
)
from core.libraries.rules_engine.core.context import ActionContext
from core.libraries.rules_engine.core.engine import RuleEngine
from core.libraries.rules_engine.core.exceptions import (
    ActionExecutionError,
    ExecutionLimitExceeded,
    ImmutableNamespaceError,
    InvalidDefinitionError,
    MutationConflictError,
    PathNotFoundError,
)
from core.libraries.rules_engine.core.expressions import ExpressionEngine
from core.libraries.rules_engine.core.memory import WorkingMemory, parse_path
from core.libraries.rules_engine.core.mutations import MutationManager
from core.libraries.rules_engine.core.registries import ComponentMetadata
from core.libraries.rules_engine.core.tracing import TraceCollector, TraceLevel

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from core.libraries.rules_engine.core.types import (
        JSONObject,
        JSONValue,
        Path,
        ValidationIssue,
    )


def _single_state_rule(
    actions: list[JSONObject],
    *,
    defaults_output: JSONObject | None = None,
    defaults_facts: JSONObject | None = None,
    conflict_policy: str = "last_write_win",
    rules: list[JSONObject] | None = None,
) -> JSONObject:
    """
    Build a minimal single-terminal-state workflow for action and mutation tests.
    """
    state_rules = rules if rules is not None else [{"id": "act", "then": actions}]
    return {
        "dsl_version": 1,
        "initial_state": "run",
        "conflict_policy": conflict_policy,
        "defaults": {
            "facts": {} if defaults_facts is None else defaults_facts,
            "output": {} if defaults_output is None else defaults_output,
        },
        "states": {"run": {"rules": state_rules, "terminal": True}},
    }


def _execute_actions(
    actions: list[JSONObject],
    *,
    defaults_output: JSONObject | None = None,
    defaults_facts: JSONObject | None = None,
    payload: JSONObject | None = None,
    conflict_policy: str = "last_write_win",
    hard_limits: ExecutionLimits | None = None,
) -> JSONObject:
    """
    Execute actions in a single terminal state and return output.
    """
    engine = (
        RuleEngine() if hard_limits is None else RuleEngine(hard_limits=hard_limits)
    )
    result = engine.execute(
        rule=_single_state_rule(
            actions,
            defaults_output=defaults_output,
            defaults_facts=defaults_facts,
            conflict_policy=conflict_policy,
        ),
        config={},
        input_schema={"type": "object"},
        output_schema={"type": "object"},
        payload={} if payload is None else payload,
    )
    return result.output


class TestBuiltinActions:
    """
    Verify all 8 built-in actions across literal, expression, and edge cases.
    """

    def test_set_literal_null_and_expression_order(self) -> None:
        """
        Set supports literal None and expressions observing prior action writes.
        """
        output = _execute_actions(
            [
                {"action": "set", "target": "output.empty", "value": None},
                {"action": "set", "target": "facts.base", "expression": "input.x * 2"},
                {
                    "action": "set",
                    "target": "output.result",
                    "expression": "facts.base + 1",
                },
            ],
            payload={"x": 5},
        )

        assert output == {"empty": None, "result": 11}

    def test_append_and_append_unique_distinguish_bool_from_int(self) -> None:
        """
        Append always adds while append_unique treats bool and int as distinct values.
        """
        output = _execute_actions(
            [
                {"action": "append", "target": "output.items", "value": 1},
                {"action": "append", "target": "output.items", "value": 1},
                {"action": "append_unique", "target": "output.items", "value": 1},
                {"action": "append_unique", "target": "output.items", "value": True},
                {"action": "append_unique", "target": "output.items", "value": True},
                {
                    "action": "append_unique",
                    "target": "output.items",
                    "value": {"a": 1, "b": [2]},
                },
                {
                    "action": "append_unique",
                    "target": "output.items",
                    "value": {"b": [2], "a": 1},
                },
                {"action": "append_unique", "target": "output.items", "value": "x"},
                {"action": "append_unique", "target": "output.items", "value": 1.0},
            ],
            defaults_output={"items": []},
        )

        assert output == {"items": [1, 1, True, {"a": 1, "b": [2]}, "x"]}

    def test_extend_and_merge_handle_empty_and_non_empty_operands(self) -> None:
        """
        Extend concatenates lists and merge shallow-merges dicts including empty ones.
        """
        output = _execute_actions(
            [
                {"action": "extend", "target": "output.items", "value": []},
                {
                    "action": "extend",
                    "target": "output.items",
                    "expression": "input.more",
                },
                {"action": "merge", "target": "output.meta", "value": {}},
                {"action": "merge", "target": "output.meta", "value": {"b": 2, "a": 9}},
            ],
            defaults_output={"items": [1], "meta": {"a": 1}},
            payload={"more": [2, 3]},
        )

        assert output == {"items": [1, 2, 3], "meta": {"a": 9, "b": 2}}

    def test_increment_supports_int_and_float_deltas(self) -> None:
        """
        Increment adds positive/negative ints and floats to finite numeric targets.
        """
        output = _execute_actions(
            [
                {"action": "increment", "target": "output.n", "value": 5},
                {"action": "increment", "target": "output.n", "value": -2},
                {"action": "increment", "target": "output.f", "value": 0.5},
            ],
            defaults_output={"n": 10, "f": 1.25},
        )

        assert output == {"n": 13, "f": 1.75}

    def test_remove_deletes_dict_key_and_list_element(self) -> None:
        """
        Remove deletes object keys and shifts list items when removing an index.
        """
        output = _execute_actions(
            [
                {"action": "remove", "target": "output.meta.drop"},
                {"action": "remove", "target": "output.items[1]"},
            ],
            defaults_output={"meta": {"keep": 1, "drop": 2}, "items": ["a", "b", "c"]},
        )

        assert output == {"meta": {"keep": 1}, "items": ["a", "c"]}

    @pytest.mark.parametrize(
        ("action_def", "expected_code", "expected_details_subset"),
        [
            (
                {"action": "raise", "message": "failed"},
                "rule_action_raised",
                {"states_visited": ["run"]},
            ),
            (
                {
                    "action": "raise",
                    "message": "blocked",
                    "code": "custom_block",
                    "details": {"reason": "limit"},
                },
                "custom_block",
                {"reason": "limit", "states_visited": ["run"]},
            ),
        ],
    )
    def test_raise_action_aborts_with_typed_error_and_details(
        self,
        action_def: JSONObject,
        expected_code: str,
        expected_details_subset: JSONObject,
    ) -> None:
        """
        Raise action aborts execution with ActionExecutionError and compiled metadata.
        """
        with pytest.raises(ActionExecutionError) as exc_info:
            _execute_actions([action_def])

        assert exc_info.value.code == expected_code
        assert exc_info.value.details is not None
        for key, value in expected_details_subset.items():
            assert exc_info.value.details[key] == value


class TestActionValidationAndTypeErrors:
    """
    Verify target/operand type checks, overflow guards, and defensive helpers.
    """

    @pytest.mark.parametrize(
        ("action_def", "defaults_output", "payload", "expected_code"),
        [
            (
                {"action": "append", "target": "output.x", "value": 1},
                {"x": "not_list"},
                {},
                "invalid_action_target_type",
            ),
            (
                {"action": "append_unique", "target": "output.x", "value": 1},
                {"x": 42},
                {},
                "invalid_action_target_type",
            ),
            (
                {"action": "extend", "target": "output.x", "value": [1]},
                {"x": {}},
                {},
                "invalid_action_target_type",
            ),
            (
                {"action": "extend", "target": "output.x", "value": "bad"},
                {"x": []},
                {},
                "invalid_action_operand_type",
            ),
            (
                {"action": "increment", "target": "output.x", "value": 1},
                {"x": True},
                {},
                "invalid_action_target_type",
            ),
            (
                {"action": "increment", "target": "output.x", "value": 1},
                {"x": "10"},
                {},
                "invalid_action_target_type",
            ),
            (
                {"action": "increment", "target": "output.x", "expression": "input.d"},
                {"x": 1},
                {"d": True},
                "invalid_action_operand_type",
            ),
            (
                {"action": "increment", "target": "output.x", "expression": "input.d"},
                {"x": 1},
                {"d": "bad"},
                "invalid_action_operand_type",
            ),
            (
                {"action": "merge", "target": "output.x", "value": {"a": 1}},
                {"x": []},
                {},
                "invalid_action_target_type",
            ),
            (
                {"action": "merge", "target": "output.x", "value": [1]},
                {"x": {}},
                {},
                "invalid_action_operand_type",
            ),
        ],
    )
    def test_wrong_target_or_operand_type_raises_action_execution_error(
        self,
        action_def: JSONObject,
        defaults_output: JSONObject,
        payload: JSONObject,
        expected_code: str,
    ) -> None:
        """
        Type mismatches in targets or operands raise ActionExecutionError.
        """
        with pytest.raises(ActionExecutionError) as exc_info:
            _execute_actions(
                [action_def],
                defaults_output=defaults_output,
                payload=payload,
            )

        assert exc_info.value.code == expected_code

    def test_increment_rejects_float_overflow_and_int_bit_cap(self) -> None:
        """
        Increment rejects non-finite float overflow and integers exceeding max_int_bits.
        """
        with pytest.raises(ActionExecutionError) as float_exc:
            _execute_actions(
                [{"action": "increment", "target": "output.x", "value": 1e308}],
                defaults_output={"x": 1e308},
            )
        assert float_exc.value.code == "non_finite_result"

        with pytest.raises(ExecutionLimitExceeded) as int_exc:
            _execute_actions(
                [{"action": "increment", "target": "output.x", "value": 200}],
                defaults_output={"x": 200},
                hard_limits=ExecutionLimits(max_int_bits=8),
            )
        assert int_exc.value.code == "json_int_too_large"

    def test_remove_missing_target_or_out_of_range_raises_path_not_found(self) -> None:
        """
        Removing a missing key or out-of-bounds index raises PathNotFoundError.
        """
        with pytest.raises(PathNotFoundError):
            _execute_actions(
                [{"action": "remove", "target": "output.items[5]"}],
                defaults_output={"items": [1]},
            )
        with pytest.raises(PathNotFoundError):
            _execute_actions(
                [{"action": "remove", "target": "output.meta.absent"}],
                defaults_output={"meta": {}},
            )

    def test_compiled_action_defensive_helpers_and_missing_target(self) -> None:
        """
        CompiledAction missing target/operand fail cleanly with typed errors.
        """
        registry = build_default_action_registry()
        memory = WorkingMemory({}, {}, {"facts": {}, "output": {}})
        budget = ExecutionBudget(ExecutionLimits())
        trace = TraceCollector(TraceLevel.BASIC)
        policy = build_default_conflict_policy_registry().resolve("last_write_win")
        manager = MutationManager(memory, policy, budget, trace)
        ctx = ActionContext(
            memory=memory,
            mutations=manager,
            budget=budget,
            expressions=ExpressionEngine(),
            trace=trace,
            state="s",
            rule_id="r",
            action_name="set",
        )

        with pytest.raises(ActionExecutionError) as no_target:
            registry.resolve("set").execute(ctx, CompiledAction(action="set", value=1))
        assert no_target.value.code == "missing_action_target"

        with pytest.raises(ActionExecutionError) as no_val:
            resolve_action_value(
                ctx, CompiledAction(action="set", target=("output", "x"))
            )
        assert no_val.value.code == "missing_action_value"

        assert ctx.read_or_missing(("output", "missing")) is MISSING
        assert repr(MISSING) == "<MISSING>"
        assert ctx.state == "s"
        assert ctx.rule_id == "r"
        assert ctx.action_name == "set"
        assert ctx.read_only_memory is not None
        assert manager.history == ()
        ctx.record_trace("custom_evt", data={"ok": True})
        assert trace.snapshot()[0].event == "custom_evt"


class TestCustomActionAndImmutableNamespaces:
    """
    Verify custom BaseAction registration and read-only namespace enforcement.
    """

    def test_custom_action_handler_executes_via_action_context(self) -> None:
        """
        Custom BaseAction registered before freeze integrates with validation and runtime.
        """

        class DoubleSetAction(BaseAction):
            """
            Write twice the resolved numeric value to target.
            """

            def validate(
                self,
                raw: Mapping[str, JSONValue],
                *,
                path: str,
                expressions: ExpressionEngine,
            ) -> list[ValidationIssue]:
                """
                Validate allowed keys, mutable target, and operand.
                """
                issues = validate_allowed_keys(
                    raw,
                    frozenset({"action", "target", "value", "expression"}),
                    path=path,
                )
                issues.extend(validate_mutable_target(raw, path=path))
                issues.extend(
                    validate_value_or_expression(
                        raw, path=path, expressions=expressions
                    )
                )
                return issues

            def compile(
                self,
                raw: Mapping[str, JSONValue],
                *,
                expressions: ExpressionEngine,
            ) -> CompiledAction:
                """
                Compile target and literal value operand.
                """
                return CompiledAction(
                    action="double_set",
                    target=parse_path(str(raw["target"])),
                    value=raw["value"],
                )

            def execute(self, context: ActionContext, action: CompiledAction) -> None:
                """
                Double the operand and store via ActionContext.write.
                """
                assert action.target is not None
                val = resolve_action_value(context, action)
                assert isinstance(val, int)
                context.write(action.target, val * 2)

        actions = build_default_action_registry(freeze=False)
        actions.register(
            "double_set",
            DoubleSetAction(),
            metadata=ComponentMetadata(
                kind="action",
                id="double_set",
                label="Double Set",
                description="Write twice the numeric value.",
                parameter_schema={"type": "object"},
                capabilities={},
            ),
        )
        actions.freeze()
        engine = RuleEngine(action_registry=actions)

        result = engine.execute(
            rule=_single_state_rule(
                [{"action": "double_set", "target": "output.v", "value": 7}]
            ),
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload={},
        )

        assert result.output == {"v": 14}

    @pytest.mark.parametrize("target", [("input", "a"), ("config", "k")])
    def test_mutation_manager_blocks_read_only_namespaces(self, target: Path) -> None:
        """
        MutationManager rejects writes and deletes on input and config namespaces.
        """
        memory = WorkingMemory({"a": 1}, {"k": 2}, {"facts": {}, "output": {}})
        policy = build_default_conflict_policy_registry().resolve("last_write_win")
        manager = MutationManager(
            memory,
            policy,
            ExecutionBudget(ExecutionLimits()),
            TraceCollector(TraceLevel.BASIC),
        )

        with pytest.raises(ImmutableNamespaceError):
            manager.write(state="s", rule_id="r", action="set", path=target, value=9)
        with pytest.raises(ImmutableNamespaceError):
            manager.delete(state="s", rule_id="r", action="remove", path=target)


class TestPathOverlapConflictsAndVisitReset:
    """
    Verify token-tuple overlap, conflict policies, scoping, and isolation.
    """

    @pytest.mark.parametrize(
        ("left", "right", "expected"),
        [
            (("output", "a"), ("output", "ab"), False),
            (("output", "a"), ("output", "a"), True),
            (("output", "a"), ("output", "a", "b"), True),
            (("output", "a", "b"), ("output", "a"), True),
            (("output", "items"), ("output", "items", 0), True),
            (("output", "items", 0), ("output", "items", 1), False),
        ],
    )
    def test_paths_overlap_uses_token_tuples_not_string_prefixes(
        self,
        left: Path,
        right: Path,
        expected: bool,
    ) -> None:
        """
        Token-tuple overlap avoids false collisions like output.a vs output.ab.
        """
        assert paths_overlap(left, right) is expected

    def test_non_overlapping_prefix_siblings_succeed_under_raise_on_conflict(
        self,
    ) -> None:
        """
        Writes to output.a and output.ab do not conflict under raise_on_conflict.
        """
        output = _execute_actions(
            [
                {"action": "set", "target": "output.a", "value": 1},
                {"action": "set", "target": "output.ab", "value": 2},
            ],
            conflict_policy="raise_on_conflict",
        )

        assert output == {"a": 1, "ab": 2}

    def test_collection_actions_and_list_remove_use_container_scope(self) -> None:
        """
        Collection writes and list removes conflict at container scope.
        """
        with pytest.raises(MutationConflictError):
            _execute_actions(
                [
                    {"action": "append", "target": "output.items", "value": 1},
                    {"action": "set", "target": "output.items[0]", "value": 9},
                ],
                defaults_output={"items": [0]},
                conflict_policy="raise_on_conflict",
            )

        with pytest.raises(MutationConflictError):
            _execute_actions(
                [
                    {"action": "remove", "target": "output.items[0]"},
                    {"action": "set", "target": "output.items[0]", "value": 9},
                ],
                defaults_output={"items": [1, 2]},
                conflict_policy="raise_on_conflict",
            )

        # Dict key remove stays scoped to the key, so sibling key write succeeds.
        dict_output = _execute_actions(
            [
                {"action": "remove", "target": "output.meta.a"},
                {"action": "set", "target": "output.meta.b", "value": 2},
            ],
            defaults_output={"meta": {"a": 1, "b": 0}},
            conflict_policy="raise_on_conflict",
        )
        assert dict_output == {"meta": {"b": 2}}

        # Delete overlapping an earlier write under first_write_win is skipped.
        skipped_delete = _execute_actions(
            [
                {"action": "set", "target": "output.meta.a", "value": 5},
                {"action": "remove", "target": "output.meta.a"},
            ],
            defaults_output={"meta": {"a": 1}},
            conflict_policy="first_write_win",
        )
        assert skipped_delete == {"meta": {"a": 5}}

    def test_first_write_win_skips_overlapping_and_keeps_first_mutation(self) -> None:
        """
        First-write-win skips subsequent overlapping mutations while allowing siblings.
        """
        output = _execute_actions(
            [
                {"action": "set", "target": "output.meta.a", "value": 1},
                {"action": "set", "target": "output.meta", "value": {"a": 99}},
                {"action": "set", "target": "output.other", "value": "ok"},
            ],
            defaults_output={"meta": {}},
            conflict_policy="first_write_win",
        )

        assert output == {"meta": {"a": 1}, "other": "ok"}

    def test_visit_local_history_resets_on_loop_revisit(self) -> None:
        """
        Conflict history clears on each state entry so loop revisits may rewrite paths.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "loop",
            "conflict_policy": "raise_on_conflict",
            "defaults": {"output": {"count": 0}},
            "states": {
                "loop": {
                    "rules": [
                        {
                            "id": "bump",
                            "when": "output.count < input.target",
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
                        {"when": "output.count < input.target", "next": "loop"},
                        {"next": "done"},
                    ],
                },
                "done": {"terminal": True},
            },
        }

        result = engine.execute(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload={"target": 3},
        )

        assert result.output == {"count": 3}
        assert result.states_visited == ("loop", "loop", "loop", "done")

    def test_state_level_conflict_policy_overrides_and_resets_next_state(self) -> None:
        """
        State conflict_policy overrides rule default and resets on subsequent states.
        """
        engine = RuleEngine()
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "override",
            "conflict_policy": "last_write_win",
            "defaults": {"output": {}},
            "states": {
                "override": {
                    "conflict_policy": "first_write_win",
                    "rules": [
                        {
                            "id": "r1",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.a",
                                    "value": "first",
                                },
                                {
                                    "action": "set",
                                    "target": "output.a",
                                    "value": "second",
                                },
                            ],
                        }
                    ],
                    "next": "inherit",
                },
                "inherit": {
                    "rules": [
                        {
                            "id": "r2",
                            "then": [
                                {
                                    "action": "set",
                                    "target": "output.b",
                                    "value": "first",
                                },
                                {
                                    "action": "set",
                                    "target": "output.b",
                                    "value": "second",
                                },
                            ],
                        }
                    ],
                    "terminal": True,
                },
            },
        }

        result = engine.execute(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload={},
        )

        assert result.output == {"a": "first", "b": "second"}

    def test_invalid_custom_conflict_decision_raises_conflict_error(self) -> None:
        """
        Custom conflict policy returning a non-MutationDecision fails loudly.
        """

        class BadPolicy(BaseConflictPolicy):
            """
            Return an invalid string instead of MutationDecision.
            """

            def resolve(
                self,
                proposed: Mutation,
                history: Sequence[Mutation],
            ) -> MutationDecision:
                """
                Return invalid value to test runtime validation.
                """
                return "apply"  # type: ignore[return-value]

        registry = build_default_conflict_policy_registry(freeze=False)
        registry.register(
            "bad_policy",
            BadPolicy(),
            metadata=ComponentMetadata(
                kind="conflict_policy",
                id="bad_policy",
                label="Bad",
                description="Returns invalid enum.",
                parameter_schema={"type": "object"},
                capabilities={},
            ),
        )
        registry.freeze()
        engine = RuleEngine(conflict_registry=registry)

        with pytest.raises(MutationConflictError) as exc_info:
            engine.execute(
                rule=_single_state_rule(
                    [{"action": "set", "target": "output.x", "value": 1}],
                    conflict_policy="bad_policy",
                ),
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                payload={},
            )

        assert exc_info.value.code == "invalid_conflict_decision"

    def test_no_reference_leaks_across_payload_memory_history_and_output(self) -> None:
        """
        Mutating payload, read copies, Mutation records, or returned output stays isolated.
        """
        nested: list[int] = [1, 2]
        mutation = Mutation(
            state="s",
            rule_id="r",
            action="set",
            path=("output", "x"),
            previous_value=MISSING,
            new_value=nested,
        )
        nested.append(3)
        assert mutation.new_value == [1, 2]

        payload: JSONObject = {"items": [10]}
        engine = RuleEngine()
        compiled = engine.compile(
            rule=_single_state_rule(
                [
                    {
                        "action": "set",
                        "target": "output.items",
                        "expression": "input.items",
                    }
                ]
            ),
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        first = engine.run(compiled, payload)
        first.output["items"].append(99)  # type: ignore[index,union-attr]
        payload["items"].append(20)  # type: ignore[union-attr]
        second = engine.run(compiled, {"items": [10]})

        assert second.output == {"items": [10]}
        with pytest.raises(InvalidDefinitionError):
            engine.execute(
                rule=_single_state_rule(
                    [{"action": "set", "target": "output.x", "value": float("inf")}]
                ),
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
                payload={},
            )
