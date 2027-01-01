"""
Unit tests for DSL compilation, validation diagnostics, limits, and JSON Pointers.
"""

from __future__ import annotations

import copy
import math
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.budget import (
    ExecutionLimits,
    ExecutionLimitsOverride,
)
from core.libraries.rules_engine.core.engine import RuleEngine
from core.libraries.rules_engine.core.exceptions import InvalidDefinitionError
from core.libraries.rules_engine.core.validation import validate_definition

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.types import JSONObject, ValidationIssue


def _valid_rule() -> JSONObject:
    """
    Return a minimal valid workflow rule definition for mutation in tests.
    """
    return {
        "dsl_version": 1,
        "initial_state": "start",
        "conflict_policy": "last_write_win",
        "defaults": {"facts": {}, "output": {"ok": True}},
        "states": {
            "start": {
                "strategy": "sequential",
                "transition_policy": "ordered_first_match",
                "rules": [
                    {
                        "id": "r1",
                        "priority": 10,
                        "when": "input.flag",
                        "then": [
                            {"action": "set", "target": "output.ok", "value": True}
                        ],
                    }
                ],
                "next": "end",
            },
            "end": {"terminal": True},
        },
    }


def _issue_codes(issues: list[ValidationIssue]) -> set[str]:
    """
    Extract diagnostic codes from a list of ValidationIssue objects.
    """
    return {issue.code for issue in issues}


def _issue_paths(issues: list[ValidationIssue]) -> set[str]:
    """
    Extract RFC 6901 pointer paths from a list of ValidationIssue objects.
    """
    return {issue.path for issue in issues}


class TestCompiledRuleImmutability:
    """
    Verify compiled workflow plans wrap mappings and isolate copies.
    """

    def test_compile_returns_immutable_plan_with_isolated_copies(self) -> None:
        """
        CompiledRule freezes top-level mappings and isolates config/defaults copies.
        """
        engine = RuleEngine()
        rule = _valid_rule()
        config: JSONObject = {"nested": {"k": [1, 2]}}

        compiled = engine.compile(
            rule=rule,
            config=config,
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        config["nested"]["k"].append(3)  # type: ignore[index,union-attr]
        copied = compiled.config_copy()
        copied["nested"]["k"].append(99)  # type: ignore[index,union-attr]
        defaults_copied = compiled.defaults_copy()
        defaults_copied["output"]["ok"] = False  # type: ignore[index]

        assert isinstance(compiled.states, MappingProxyType)
        assert isinstance(compiled.config, MappingProxyType)
        assert isinstance(compiled.defaults, MappingProxyType)
        assert compiled.config_copy() == {"nested": {"k": [1, 2]}}
        assert compiled.defaults_copy() == {"facts": {}, "output": {"ok": True}}
        with pytest.raises(AttributeError):
            compiled.initial_state = "other"  # type: ignore[misc]

    def test_compile_rejects_invalid_definition_without_prior_validate_call(
        self,
    ) -> None:
        """
        RuleEngine.compile raises InvalidDefinitionError carrying structured issues.
        """
        engine = RuleEngine()
        rule = _valid_rule()
        rule["dsl_version"] = 2

        with pytest.raises(InvalidDefinitionError) as exc_info:
            engine.compile(
                rule=rule,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )

        assert exc_info.value.code == "invalid_definition"
        assert "unsupported_dsl_version" in _issue_codes(list(exc_info.value.issues))
        assert engine.action_registry is not None
        assert engine.inference_registry is not None
        assert engine.transition_registry is not None
        assert engine.conflict_registry is not None
        assert engine.function_registry is not None
        assert engine.hard_limits.max_state_visits == 50


class TestUnknownRegistriesAndMalformedStructure:
    """
    Verify registry lookups, root/state structure, and action schema checks.
    """

    @pytest.mark.parametrize(
        ("mutator_key", "expected_code", "expected_path"),
        [
            ("conflict_policy", "unknown_conflict_policy", "/rule/conflict_policy"),
            ("strategy", "unknown_inference_strategy", "/rule/states/start/strategy"),
            (
                "transition_policy",
                "unknown_transition_policy",
                "/rule/states/start/transition_policy",
            ),
            (
                "action",
                "unknown_action",
                "/rule/states/start/rules/0/then/0/action",
            ),
        ],
    )
    def test_unknown_registry_component_reports_code_and_pointer(
        self,
        mutator_key: str,
        expected_code: str,
        expected_path: str,
    ) -> None:
        """
        Unknown registry identifiers produce accurate diagnostic codes and paths.
        """
        rule = _valid_rule()
        if mutator_key == "conflict_policy":
            rule["conflict_policy"] = "missing_policy"
        elif mutator_key in ("strategy", "transition_policy"):
            rule["states"]["start"][mutator_key] = "missing_component"  # type: ignore[index]
        else:
            rule["states"]["start"]["rules"][0]["then"][0]["action"] = "missing_action"  # type: ignore[index]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert expected_code in _issue_codes(issues)
        assert expected_path in _issue_paths(issues)

    @pytest.mark.parametrize(
        ("bad_action", "expected_code"),
        [
            ("not_a_dict", "invalid_action"),
            ({"target": "output.ok", "value": 1}, "invalid_action_name"),
            ({"action": ""}, "invalid_action_name"),
            (
                {"action": "set", "target": "output.ok", "value": 1, "extra": 2},
                "unknown_action_field",
            ),
            ({"action": "set", "target": "", "value": 1}, "invalid_action_target"),
            (
                {"action": "set", "target": "input.x", "value": 1},
                "immutable_namespace",
            ),
            (
                {"action": "set", "target": "output..bad", "value": 1},
                "path_resolution_error",
            ),
            (
                {"action": "set", "target": "output.ok", "value": 1, "expression": "1"},
                "conflicting_action_operands",
            ),
            ({"action": "set", "target": "output.ok"}, "missing_action_operand"),
            (
                {"action": "set", "target": "output.ok", "expression": "   "},
                "invalid_expression",
            ),
            (
                {"action": "set", "target": "output.ok", "value": math.nan},
                "non_finite_number",
            ),
            ({"action": "remove", "target": "output"}, "invalid_action_target"),
            ({"action": "raise", "message": ""}, "invalid_action_message"),
            (
                {"action": "raise", "message": "boom", "code": " "},
                "invalid_action_code",
            ),
            (
                {"action": "raise", "message": "boom", "details": ["bad"]},
                "invalid_action_details",
            ),
            (
                {"action": "raise", "message": "boom", "details": {"x": math.inf}},
                "non_finite_number",
            ),
        ],
    )
    def test_malformed_action_reports_expected_diagnostic(
        self,
        bad_action: object,
        expected_code: str,
    ) -> None:
        """
        Malformed actions emit targeted validation codes without aborting early.
        """
        rule = _valid_rule()
        rule["states"]["start"]["rules"][0]["then"] = [bad_action]  # type: ignore[index]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert expected_code in _issue_codes(issues)

    def test_duplicate_rule_id_rejected_in_same_state_allowed_across_states(
        self,
    ) -> None:
        """
        Duplicate atomic rule IDs fail inside one state but pass across distinct states.
        """
        rule = _valid_rule()
        dup = copy.deepcopy(rule["states"]["start"]["rules"][0])  # type: ignore[index]
        rule["states"]["start"]["rules"].append(dup)  # type: ignore[index]

        dup_issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        cross_state = _valid_rule()
        cross_state["states"]["end"]["rules"] = [  # type: ignore[index]
            copy.deepcopy(cross_state["states"]["start"]["rules"][0])  # type: ignore[index]
        ]
        ok_issues = validate_definition(
            rule=cross_state,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert "duplicate_rule_id" in _issue_codes(dup_issues)
        assert "/rule/states/start/rules/1/id" in _issue_paths(dup_issues)
        assert ok_issues == []

    @pytest.mark.parametrize(
        ("field_value", "expected_code"),
        [
            (True, "unsupported_dsl_version"),
            (2, "unsupported_dsl_version"),
            (None, "unsupported_dsl_version"),
        ],
    )
    def test_invalid_dsl_version_rejected(
        self,
        field_value: object,
        expected_code: str,
    ) -> None:
        """
        Non-1 or boolean dsl_version values emit unsupported_dsl_version.
        """
        rule = _valid_rule()
        rule["dsl_version"] = field_value

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert expected_code in _issue_codes(issues)

    def test_structural_errors_collected_together_in_single_pass(self) -> None:
        """
        Independent rule, atomic rule, and transition errors are all returned together.
        """
        rule = _valid_rule()
        rule["extra_root"] = 1
        rule["states"]["start"]["extra_state"] = 1  # type: ignore[index]
        rule["states"]["start"]["rules"].append("bad_rule")  # type: ignore[index]
        rule["states"]["start"]["rules"].append(  # type: ignore[index]
            {"id": "", "priority": True, "then": [], "extra_atomic": 1}
        )

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        codes = _issue_codes(issues)

        assert {
            "unknown_rule_field",
            "unknown_state_field",
            "invalid_atomic_rule",
            "invalid_rule_id",
            "invalid_rule_priority",
            "invalid_action_list",
            "unknown_atomic_rule_field",
        }.issubset(codes)

    def test_missing_or_unknown_states_and_bad_names_reported(self) -> None:
        """
        Missing states, unknown initial_state, and blank state names produce issues.
        """
        no_states = _valid_rule()
        no_states["states"] = {}
        unknown_init = _valid_rule()
        unknown_init["initial_state"] = "ghost"
        blank_init = _valid_rule()
        blank_init["initial_state"] = "   "
        bad_state = _valid_rule()
        bad_state["states"][""] = {"terminal": True}  # type: ignore[index]
        bad_state["states"]["non_obj"] = "bad"  # type: ignore[index]
        bad_state["states"]["start"]["rules"] = "not_list"  # type: ignore[index]

        assert "invalid_states" in _issue_codes(
            validate_definition(
                rule=no_states,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        )
        assert "unknown_initial_state" in _issue_codes(
            validate_definition(
                rule=unknown_init,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        )
        assert "invalid_initial_state" in _issue_codes(
            validate_definition(
                rule=blank_init,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        )
        bad_codes = _issue_codes(
            validate_definition(
                rule=bad_state,
                config={},
                input_schema={"type": "object"},
                output_schema={"type": "object"},
            )
        )
        assert {"invalid_state_name", "invalid_state", "invalid_rules_list"}.issubset(
            bad_codes
        )

    def test_state_level_conflict_policy_override_accepted(self) -> None:
        """
        Issue #35/#93 allows states.<state>.conflict_policy to override rule default.
        """
        rule = _valid_rule()
        rule["states"]["start"]["conflict_policy"] = "first_write_win"  # type: ignore[index]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert issues == []


class TestExitExclusivityAndGraphValidation:
    """
    Verify routing exit rules, reachability, terminal presence, and dead branches.
    """

    @pytest.mark.parametrize(
        ("state_override", "expected_code"),
        [
            ({"terminal": True, "next": "end"}, "terminal_has_next"),
            (
                {
                    "terminal": True,
                    "transitions": [{"when": "input.flag", "next": "end"}],
                },
                "terminal_has_transitions",
            ),
            ({"terminal": "yes"}, "invalid_terminal_flag"),
            ({}, "missing_state_transition"),
            ({"next": "missing_state"}, "unknown_transition_target"),
            ({"next": ""}, "invalid_transition_target"),
            ({"transitions": []}, "invalid_transitions"),
            ({"transitions": ["bad"]}, "invalid_transition"),
            (
                {"transitions": [{"when": "input.flag", "next": "missing"}]},
                "unknown_transition_target",
            ),
            (
                {"transitions": [{"when": "input.flag", "next": ""}]},
                "invalid_transition_target",
            ),
            (
                {"transitions": [{"when": "input.flag", "next": "end", "x": 1}]},
                "unknown_transition_field",
            ),
        ],
    )
    def test_invalid_state_routing_rejected(
        self,
        state_override: JSONObject,
        expected_code: str,
    ) -> None:
        """
        Invalid terminal, next, and transition declarations report exact codes.
        """
        rule = _valid_rule()
        rule["states"]["start"] = {"rules": [], **state_override}  # type: ignore[index]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert expected_code in _issue_codes(issues)

    def test_non_terminal_state_with_both_next_and_transitions_rejected(self) -> None:
        """
        Non-terminal state specifying both next and transitions violates exit exclusivity.
        """
        rule = _valid_rule()
        rule["states"]["start"]["transitions"] = [  # type: ignore[index]
            {"when": "input.flag", "next": "end"}
        ]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert "conflicting_state_transitions" in _issue_codes(issues)

    def test_unreachable_orphan_state_and_dead_branch_invalid_expression_reported(
        self,
    ) -> None:
        """
        Orphan states are flagged and invalid expressions inside dead branches still fail.
        """
        rule = _valid_rule()
        rule["states"]["orphan"] = {  # type: ignore[index]
            "rules": [
                {
                    "id": "dead_rule",
                    "when": "1 +",
                    "then": [
                        {
                            "action": "set",
                            "target": "output.dead",
                            "expression": "unknown_fn(1)",
                        }
                    ],
                }
            ],
            "transitions": [{"when": "bad syntax (", "next": "end"}],
        }

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        paths = _issue_paths(issues)

        assert "unreachable_state" in _issue_codes(issues)
        assert "/rule/states/orphan" in paths
        assert "/rule/states/orphan/rules/0/when" in paths
        assert "/rule/states/orphan/rules/0/then/0/expression" in paths
        assert "/rule/states/orphan/transitions/0/when" in paths

    def test_cycle_without_reachable_terminal_state_rejected(self) -> None:
        """
        Workflow with no reachable terminal state fails with missing_terminal_state.
        """
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "a",
            "states": {
                "a": {"next": "b"},
                "b": {"next": "a"},
            },
        }

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert "missing_terminal_state" in _issue_codes(issues)


class TestDefaultsSchemasConfigLimitsAndPointers:
    """
    Verify defaults/config/schema validation, limit caps, and RFC 6901 escaping.
    """

    @pytest.mark.parametrize(
        ("bad_rule", "bad_config", "in_schema", "out_schema", "expected_path"),
        [
            ([], {}, {"type": "object"}, {"type": "object"}, "/rule"),
            (_valid_rule(), ["bad"], {"type": "object"}, {"type": "object"}, "/config"),
            (
                _valid_rule(),
                {"x": math.inf},
                {"type": "object"},
                {"type": "object"},
                "/config/x",
            ),
            (_valid_rule(), {}, "not_dict", {"type": "object"}, "/input_schema"),
            (
                _valid_rule(),
                {},
                {"type": "invalid_type"},
                {"type": "object"},
                "/input_schema",
            ),
            (
                _valid_rule(),
                {},
                {"type": "object"},
                {"type": "not_a_type"},
                "/output_schema",
            ),
        ],
    )
    def test_non_object_inputs_and_invalid_schemas_emit_pointer_paths(
        self,
        bad_rule: object,
        bad_config: object,
        in_schema: object,
        out_schema: object,
        expected_path: str,
    ) -> None:
        """
        Non-object rule/config and invalid schemas fail with RFC 6901 pointer paths.
        """
        issues = validate_definition(
            rule=bad_rule,  # type: ignore[arg-type]
            config=bad_config,  # type: ignore[arg-type]
            input_schema=in_schema,  # type: ignore[arg-type]
            output_schema=out_schema,  # type: ignore[arg-type]
        )

        assert any(
            issue.path == expected_path or issue.path.startswith(expected_path)
            for issue in issues
        )

    @pytest.mark.parametrize(
        ("defaults_value", "expected_code"),
        [
            (["not", "dict"], "invalid_defaults"),
            ({"input": {}}, "invalid_defaults_namespace"),
            ({"facts": ["not", "dict"]}, "invalid_defaults_namespace"),
            ({"output": {"bad": math.nan}}, "non_finite_number"),
        ],
    )
    def test_invalid_defaults_rejected(
        self,
        defaults_value: object,
        expected_code: str,
    ) -> None:
        """
        Non-object defaults, disallowed namespaces, and bad JSON values fail cleanly.
        """
        rule = _valid_rule()
        rule["defaults"] = defaults_value  # type: ignore[assignment]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert expected_code in _issue_codes(issues)

    @pytest.mark.parametrize(
        ("limits_value", "expected_code"),
        [
            ("bad", "invalid_limits_type"),
            ({"unknown_cap": 10}, "unknown_limit_field"),
            ({"max_state_visits": 0}, "invalid_limit_value"),
            ({"max_state_visits": -3}, "invalid_limit_value"),
            ({"max_state_visits": True}, "invalid_limit_value"),
            ({"max_state_visits": 51}, "limit_override_loosens_cap"),
        ],
    )
    def test_invalid_rule_limits_rejected(
        self,
        limits_value: object,
        expected_code: str,
    ) -> None:
        """
        Malformed, non-positive, boolean, unknown, or loosening rule limits fail.
        """
        rule = _valid_rule()
        rule["limits"] = limits_value  # type: ignore[assignment]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert expected_code in _issue_codes(issues)

    def test_rfc6901_escaping_applied_to_state_names_with_slash_and_tilde(
        self,
    ) -> None:
        """
        Diagnostic paths escape '/' as '~1' and '~' as '~0' per RFC 6901.
        """
        rule = _valid_rule()
        rule["states"]["a/b~c"] = {"rules": [], "next": "missing"}  # type: ignore[index]

        issues = validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        paths = _issue_paths(issues)

        assert "/rule/states/a~1b~0c" in paths
        assert "/rule/states/a~1b~0c/next" in paths

    def test_execution_limits_and_override_direct_validation(self) -> None:
        """
        ExecutionLimits and ExecutionLimitsOverride reject bad values and loosening.
        """
        base = ExecutionLimits(max_state_visits=10)
        assert base.tighten(None) is base
        assert (
            base.tighten(ExecutionLimitsOverride(max_state_visits=4)).max_state_visits
            == 4
        )
        assert base.tighten({"max_state_visits": 10}).max_state_visits == 10

        with pytest.raises(InvalidDefinitionError):
            ExecutionLimits(max_state_visits=0)
        with pytest.raises(InvalidDefinitionError):
            ExecutionLimitsOverride(max_state_visits=True)  # type: ignore[arg-type]
        with pytest.raises(InvalidDefinitionError):
            ExecutionLimitsOverride.from_mapping(["bad"])  # type: ignore[arg-type]
        with pytest.raises(InvalidDefinitionError):
            ExecutionLimitsOverride.from_mapping({"nope": 1})
        with pytest.raises(InvalidDefinitionError):
            ExecutionLimitsOverride.from_mapping({"max_state_visits": -1})
        with pytest.raises(InvalidDefinitionError):
            base.tighten({"max_state_visits": 11})

    def test_mapping_proxy_accepted_for_rule_config_payload_and_limits(self) -> None:
        """
        MappingProxyType inputs work for rule, config, payload, and limits override.
        """
        engine = RuleEngine()
        rule = MappingProxyType(_valid_rule())
        config = MappingProxyType({"env": "test"})
        payload = MappingProxyType({"flag": True})
        limits = MappingProxyType({"max_state_visits": 5})

        result = engine.execute(
            rule=rule,
            config=config,
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            payload=payload,
            limits=limits,
        )

        assert result.output == {"ok": True}
        assert result.final_state == "end"

    @pytest.mark.parametrize(
        ("action_def", "expected_path"),
        [
            (
                {"action": "set", "target": "output.text", "value": "x" * 66_000},
                "/rule/states/s/rules/0/then/0/value",
            ),
            (
                {
                    "action": "raise",
                    "message": "stop",
                    "details": {"blob": "x" * 66_000},
                },
                "/rule/states/s/rules/0/then/0/details/blob",
            ),
        ],
    )
    def test_hard_limits_max_string_length_honored_for_action_value_and_raise_details(
        self,
        action_def: JSONObject,
        expected_path: str,
    ) -> None:
        """
        Custom max_string_length above default JSONLimits governs action values and details.
        """
        rule: JSONObject = {
            "dsl_version": 1,
            "initial_state": "s",
            "states": {
                "s": {
                    "rules": [{"id": "long_val", "then": [action_def]}],
                    "terminal": True,
                }
            },
        }
        relaxed = RuleEngine(hard_limits=ExecutionLimits(max_string_length=70_000))
        default_engine = RuleEngine()

        relaxed_issues = relaxed.validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        default_issues = default_engine.validate_definition(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        assert relaxed_issues == []
        assert relaxed.compile(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        assert [issue.path for issue in default_issues] == [expected_path]
