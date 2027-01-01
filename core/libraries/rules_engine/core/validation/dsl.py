"""
Comprehensive DSL, schema, component, expression, graph, and limits validation.

Collects independent RFC 6901 JSON Pointer ``ValidationIssue`` diagnostics
without aborting on the first failure.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.actions.base import use_json_limits
from core.libraries.rules_engine.core.actions.builtins import (
    build_default_action_registry,
)
from core.libraries.rules_engine.core.budget import (
    DEFAULT_EXECUTION_LIMITS,
    ExecutionLimits,
)
from core.libraries.rules_engine.core.conflicts.policies import (
    DEFAULT_CONFLICT_POLICY,
    build_default_conflict_policy_registry,
)
from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    InvalidExpressionError,
    RuleValidationError,
    SchemaValidationError,
)
from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
from core.libraries.rules_engine.core.inference.strategies import (
    DEFAULT_INFERENCE_STRATEGY,
    build_default_inference_registry,
)
from core.libraries.rules_engine.core.schemas.json_validation import (
    join_json_pointer,
    validate_json_value,
)
from core.libraries.rules_engine.core.schemas.validator import JSONSchemaValidator
from core.libraries.rules_engine.core.transitions.policies import (
    DEFAULT_TRANSITION_POLICY,
    build_default_transition_registry,
)
from core.libraries.rules_engine.core.types import ValidationIssue

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.actions.base import BaseAction
    from core.libraries.rules_engine.core.conflicts.base import BaseConflictPolicy
    from core.libraries.rules_engine.core.inference.base import BaseInferenceStrategy
    from core.libraries.rules_engine.core.registries.registry import Registry
    from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy
    from core.libraries.rules_engine.core.types import JSONValue

SUPPORTED_DSL_VERSION = 1

_RULE_ALLOWED_KEYS: frozenset[str] = frozenset(
    {"dsl_version", "initial_state", "conflict_policy", "defaults", "limits", "states"}
)
_STATE_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "strategy",
        "transition_policy",
        "conflict_policy",
        "rules",
        "next",
        "transitions",
        "terminal",
    }
)
_ATOMIC_RULE_ALLOWED_KEYS: frozenset[str] = frozenset(
    {"id", "priority", "when", "then"}
)
_TRANSITION_ALLOWED_KEYS: frozenset[str] = frozenset({"when", "next"})
_DEFAULT_NAMESPACES: frozenset[str] = frozenset({"facts", "output"})
_LIMIT_FIELDS: frozenset[str] = frozenset(item.name for item in fields(ExecutionLimits))


@dataclass(frozen=True)
class _ValidationEnv:
    """
    Bundled registries, engines, and hard caps for one validation pass.
    """

    actions: Registry[BaseAction]
    inference: Registry[BaseInferenceStrategy]
    transitions: Registry[BaseTransitionPolicy]
    conflicts: Registry[BaseConflictPolicy]
    expressions: ExpressionEngine
    schemas: JSONSchemaValidator
    hard_limits: ExecutionLimits


def _issue(code: str, message: str, path: str) -> ValidationIssue:
    """
    Construct a ``ValidationIssue`` with explicit code, message, and pointer path.
    """
    return ValidationIssue(code=code, message=message, path=path)


def _is_non_empty_str(value: object) -> bool:
    """
    Return True when ``value`` is a string containing non-whitespace characters.
    """
    return isinstance(value, str) and bool(value.strip())


def _is_strict_int(value: object) -> bool:
    """
    Return True for integers excluding booleans.
    """
    return isinstance(value, int) and not isinstance(value, bool)


def _check_allowed_keys(
    mapping: Mapping[str, JSONValue],
    allowed: frozenset[str],
    base_path: str,
    code: str,
) -> list[ValidationIssue]:
    """
    Report every key in ``mapping`` outside ``allowed``.
    """
    return [
        _issue(code, f"Unexpected field '{key}'.", join_json_pointer(base_path, key))
        for key in sorted(mapping)
        if key not in allowed
    ]


def _prefix_issue_path(base_path: str, issue_path: str) -> str:
    """
    Join a schema root prefix with a relative JSON Pointer issue path.
    """
    if not issue_path:
        return base_path
    normalized = issue_path if issue_path.startswith("/") else f"/{issue_path}"
    return f"{base_path}{normalized}"


def _validate_json_object(
    value: object,
    path: str,
    env: _ValidationEnv,
    *,
    code: str,
    label: str,
) -> list[ValidationIssue]:
    """
    Ensure ``value`` is a mapping passing strict JSON validation under ``hard_limits``.
    """
    if not isinstance(value, Mapping):
        return [_issue(code, f"{label} must be a JSON object.", path)]
    try:
        validate_json_value(
            dict(value),
            limits=env.hard_limits.to_json_limits(),
            path=path,
        )
    except (RuleValidationError, ExecutionLimitExceeded) as exc:
        if exc.issues:
            return list(exc.issues)
        return [_issue(exc.code, exc.message, path)]
    return []


def _validate_schema(
    schema: object,
    path: str,
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Compile one JSON Schema document and return prefixed diagnostics on failure.
    """
    if not isinstance(schema, dict):
        return [_issue("invalid_schema", "JSON Schema must be an object.", path)]
    try:
        env.schemas.compile(schema)
    except (SchemaValidationError, ExecutionLimitExceeded) as exc:
        if exc.issues:
            return [
                ValidationIssue(
                    code=item.code,
                    message=item.message,
                    path=_prefix_issue_path(path, item.path),
                    details=item.details,
                )
                for item in exc.issues
            ]
        return [_issue(exc.code, exc.message, path)]
    return []


def _validate_expression_str(
    source: object,
    path: str,
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Compile an expression string and report syntax, allowlist, or limit failures.
    """
    if not _is_non_empty_str(source):
        return [
            _issue("invalid_expression", "Expression must be a non-empty string.", path)
        ]
    try:
        env.expressions.compile(str(source))
    except (InvalidExpressionError, ExecutionLimitExceeded) as exc:
        return [_issue(exc.code, exc.message, path)]
    return []


def _validate_top_level_fields(
    rule: Mapping[str, JSONValue],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate ``dsl_version``, ``conflict_policy``, ``defaults``, and ``limits``.
    """
    issues = _check_allowed_keys(
        rule, _RULE_ALLOWED_KEYS, "/rule", "unknown_rule_field"
    )
    version = rule.get("dsl_version")
    if not _is_strict_int(version) or version != SUPPORTED_DSL_VERSION:
        issues.append(
            _issue(
                "unsupported_dsl_version",
                f"'dsl_version' must be integer {SUPPORTED_DSL_VERSION}.",
                "/rule/dsl_version",
            )
        )
    policy = rule.get("conflict_policy", DEFAULT_CONFLICT_POLICY)
    if not _is_non_empty_str(policy) or policy not in env.conflicts:
        issues.append(
            _issue(
                "unknown_conflict_policy",
                f"Unknown or invalid conflict policy '{policy}'.",
                "/rule/conflict_policy",
            )
        )
    issues.extend(_validate_defaults(rule, env))
    issues.extend(_validate_rule_limits(rule, env))
    return issues


def _validate_defaults(
    rule: Mapping[str, JSONValue],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate optional ``/rule/defaults`` holding ``facts`` and/or ``output`` dicts.
    """
    if "defaults" not in rule:
        return []
    defaults = rule["defaults"]
    if not isinstance(defaults, dict):
        return [
            _issue(
                "invalid_defaults",
                "'defaults' must be a JSON object.",
                "/rule/defaults",
            )
        ]
    issues = _check_allowed_keys(
        defaults, _DEFAULT_NAMESPACES, "/rule/defaults", "invalid_defaults_namespace"
    )
    for ns in sorted(_DEFAULT_NAMESPACES):
        if ns in defaults:
            issues.extend(
                _validate_json_object(
                    defaults[ns],
                    join_json_pointer("/rule/defaults", ns),
                    env,
                    code="invalid_defaults_namespace",
                    label=f"Defaults namespace '{ns}'",
                )
            )
    return issues


def _validate_rule_limits(
    rule: Mapping[str, JSONValue],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate optional rule-level execution limits ensuring caps only tighten.
    """
    if "limits" not in rule:
        return []
    limits = rule["limits"]
    if not isinstance(limits, dict):
        return [
            _issue(
                "invalid_limits_type", "'limits' must be a JSON object.", "/rule/limits"
            )
        ]
    issues: list[ValidationIssue] = []
    for key in sorted(limits):
        item_path = join_json_pointer("/rule/limits", key)
        if key not in _LIMIT_FIELDS:
            issues.append(
                _issue(
                    "unknown_limit_field",
                    f"Unknown execution limit '{key}'.",
                    item_path,
                )
            )
            continue
        value = limits[key]
        if not _is_strict_int(value) or int(value) < 1:  # type: ignore[arg-type]  # guarded by _is_strict_int
            issues.append(
                _issue(
                    "invalid_limit_value",
                    f"Limit '{key}' must be a positive integer.",
                    item_path,
                )
            )
            continue
        cap: int = getattr(env.hard_limits, key)
        if int(value) > cap:  # type: ignore[arg-type]  # guarded by _is_strict_int
            issues.append(
                _issue(
                    "limit_override_loosens_cap",
                    f"Limit '{key}' override ({value}) exceeds hard cap ({cap}).",
                    item_path,
                )
            )
    return issues


def _validate_action(
    action: object,
    path: str,
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate one action object and delegate operand checks to its registry handler.
    """
    if not isinstance(action, dict):
        return [_issue("invalid_action", "Action entry must be a JSON object.", path)]
    action_name = action.get("action")
    if not _is_non_empty_str(action_name):
        return [
            _issue(
                "invalid_action_name",
                "Action must define a non-empty string 'action' field.",
                join_json_pointer(path, "action"),
            )
        ]
    if action_name not in env.actions:
        return [
            _issue(
                "unknown_action",
                f"Unknown action '{action_name}'.",
                join_json_pointer(path, "action"),
            )
        ]
    impl = env.actions.resolve(str(action_name))
    return impl.validate(action, path=path, expressions=env.expressions)


def _validate_atomic_rule(
    atomic: object,
    path: str,
    seen_ids: set[str],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate one atomic rule's identity, priority, guard expression, and actions.
    """
    if not isinstance(atomic, dict):
        return [
            _issue("invalid_atomic_rule", "Rule entry must be a JSON object.", path)
        ]
    issues = _check_allowed_keys(
        atomic, _ATOMIC_RULE_ALLOWED_KEYS, path, "unknown_atomic_rule_field"
    )
    rule_id = atomic.get("id")
    if not _is_non_empty_str(rule_id):
        issues.append(
            _issue(
                "invalid_rule_id",
                "Rule 'id' must be a non-empty string.",
                join_json_pointer(path, "id"),
            )
        )
    elif str(rule_id) in seen_ids:
        issues.append(
            _issue(
                "duplicate_rule_id",
                f"Duplicate rule id '{rule_id}' in state.",
                join_json_pointer(path, "id"),
            )
        )
    else:
        seen_ids.add(str(rule_id))
    if "priority" in atomic and not _is_strict_int(atomic["priority"]):
        issues.append(
            _issue(
                "invalid_rule_priority",
                "Rule 'priority' must be an integer.",
                join_json_pointer(path, "priority"),
            )
        )
    if "when" in atomic:
        issues.extend(
            _validate_expression_str(
                atomic["when"], join_json_pointer(path, "when"), env
            )
        )
    issues.extend(_validate_then_list(atomic, path, env))
    return issues


def _validate_then_list(
    atomic: Mapping[str, JSONValue],
    path: str,
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate a rule's non-empty ``then`` action list.
    """
    then_path = join_json_pointer(path, "then")
    actions = atomic.get("then")
    if not isinstance(actions, list) or not actions:
        return [
            _issue(
                "invalid_action_list",
                "Rule 'then' must be a non-empty list of actions.",
                then_path,
            )
        ]
    issues: list[ValidationIssue] = []
    for index, action in enumerate(actions):
        issues.extend(
            _validate_action(action, join_json_pointer(then_path, index), env)
        )
    return issues


def _validate_transition_entry(
    entry: object,
    path: str,
    state_names: set[str],
    env: _ValidationEnv,
    *,
    is_last: bool,
) -> list[ValidationIssue]:
    """
    Validate one transition object, allowing omitted ``when`` only when last.
    """
    if not isinstance(entry, dict):
        return [
            _issue(
                "invalid_transition", "Transition entry must be a JSON object.", path
            )
        ]
    issues = _check_allowed_keys(
        entry, _TRANSITION_ALLOWED_KEYS, path, "unknown_transition_field"
    )
    if "when" in entry:
        issues.extend(
            _validate_expression_str(
                entry["when"], join_json_pointer(path, "when"), env
            )
        )
    elif not is_last:
        issues.append(
            _issue(
                "misplaced_unconditional_transition",
                "Unconditional fallback transition must be the last entry in 'transitions'.",
                path,
            )
        )
    target = entry.get("next")
    next_path = join_json_pointer(path, "next")
    if not _is_non_empty_str(target):
        issues.append(
            _issue(
                "invalid_transition_target",
                "Transition 'next' must be a non-empty state name.",
                next_path,
            )
        )
    elif str(target) not in state_names:
        issues.append(
            _issue(
                "unknown_transition_target",
                f"Transition target state '{target}' does not exist.",
                next_path,
            )
        )
    return issues


def _validate_terminal_routing(
    has_next: bool,
    has_transitions: bool,
    state_path: str,
) -> list[ValidationIssue]:
    """
    Reject ``next`` or ``transitions`` on states marked ``terminal: true``.
    """
    issues: list[ValidationIssue] = []
    if has_next:
        issues.append(
            _issue(
                "terminal_has_next",
                "Terminal state cannot define 'next'.",
                join_json_pointer(state_path, "next"),
            )
        )
    if has_transitions:
        issues.append(
            _issue(
                "terminal_has_transitions",
                "Terminal state cannot define 'transitions'.",
                join_json_pointer(state_path, "transitions"),
            )
        )
    return issues


def _validate_non_terminal_routing(
    state_def: Mapping[str, JSONValue],
    state_path: str,
    state_names: set[str],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Require exactly one of ``next`` or ``transitions`` and validate its contents.
    """
    has_next = "next" in state_def
    has_transitions = "transitions" in state_def
    if not has_next and not has_transitions:
        return [
            _issue(
                "missing_state_transition",
                "Non-terminal state must define 'next' or 'transitions'.",
                state_path,
            )
        ]
    issues: list[ValidationIssue] = []
    if has_next and has_transitions:
        issues.append(
            _issue(
                "conflicting_state_transitions",
                "Non-terminal state must define either 'next' or 'transitions', not both.",
                state_path,
            )
        )
    if has_next:
        issues.extend(
            _validate_next_state(
                state_def["next"], join_json_pointer(state_path, "next"), state_names
            )
        )
    if has_transitions:
        issues.extend(
            _validate_transitions_list(
                state_def["transitions"],
                join_json_pointer(state_path, "transitions"),
                state_names,
                env,
            )
        )
    return issues


def _validate_state_routing(
    state_def: Mapping[str, JSONValue],
    state_path: str,
    state_names: set[str],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Enforce exit exclusivity: exactly one of ``terminal: true``, ``next``, or ``transitions``.
    """
    terminal = state_def.get("terminal", False)
    if not isinstance(terminal, bool):
        return [
            _issue(
                "invalid_terminal_flag",
                "State 'terminal' must be a boolean.",
                join_json_pointer(state_path, "terminal"),
            )
        ]
    if terminal:
        return _validate_terminal_routing(
            "next" in state_def, "transitions" in state_def, state_path
        )
    return _validate_non_terminal_routing(state_def, state_path, state_names, env)


def _validate_next_state(
    target: object,
    path: str,
    state_names: set[str],
) -> list[ValidationIssue]:
    """
    Validate a state's unconditional or fallback ``next`` target.
    """
    if not _is_non_empty_str(target):
        return [
            _issue(
                "invalid_transition_target",
                "State 'next' must be a non-empty state name.",
                path,
            )
        ]
    if str(target) not in state_names:
        return [
            _issue(
                "unknown_transition_target",
                f"Target state '{target}' does not exist.",
                path,
            )
        ]
    return []


def _validate_transitions_list(
    transitions: object,
    path: str,
    state_names: set[str],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate a state's ``transitions`` array entries.
    """
    if not isinstance(transitions, list) or not transitions:
        return [
            _issue(
                "invalid_transitions",
                "State 'transitions' must be a non-empty list.",
                path,
            )
        ]
    issues: list[ValidationIssue] = []
    last_index = len(transitions) - 1
    for index, entry in enumerate(transitions):
        issues.extend(
            _validate_transition_entry(
                entry,
                join_json_pointer(path, index),
                state_names,
                env,
                is_last=index == last_index,
            )
        )
    return issues


def _validate_state_conflict_policy(
    state_def: Mapping[str, JSONValue],
    state_path: str,
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate optional state-level ``conflict_policy`` override against the registry.
    """
    if "conflict_policy" not in state_def:
        return []
    conflict_policy = state_def["conflict_policy"]
    if not _is_non_empty_str(conflict_policy) or conflict_policy not in env.conflicts:
        return [
            _issue(
                "unknown_conflict_policy",
                f"Unknown or invalid conflict policy '{conflict_policy}'.",
                join_json_pointer(state_path, "conflict_policy"),
            )
        ]
    return []


def _validate_state_components(
    state_name: str,
    state_def: Mapping[str, JSONValue],
    state_path: str,
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate strategy and transition policy registrations and invoke their hooks.
    """
    issues: list[ValidationIssue] = []
    strategy = state_def.get("strategy", DEFAULT_INFERENCE_STRATEGY)
    if not _is_non_empty_str(strategy) or strategy not in env.inference:
        issues.append(
            _issue(
                "unknown_inference_strategy",
                f"Unknown inference strategy '{strategy}'.",
                join_json_pointer(state_path, "strategy"),
            )
        )
    else:
        issues.extend(
            env.inference.resolve(str(strategy)).validate(
                state_name, state_def, path=state_path
            )
        )
    policy = state_def.get("transition_policy", DEFAULT_TRANSITION_POLICY)
    if not _is_non_empty_str(policy) or policy not in env.transitions:
        issues.append(
            _issue(
                "unknown_transition_policy",
                f"Unknown transition policy '{policy}'.",
                join_json_pointer(state_path, "transition_policy"),
            )
        )
    else:
        issues.extend(
            env.transitions.resolve(str(policy)).validate(
                state_name, state_def, path=state_path
            )
        )
    issues.extend(_validate_state_conflict_policy(state_def, state_path, env))
    return issues


def _validate_state(
    state_name: str,
    state_def: object,
    state_names: set[str],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate a single workflow state definition including rules and transitions.
    """
    state_path = join_json_pointer("/rule/states", state_name)
    if not _is_non_empty_str(state_name):
        return [
            _issue(
                "invalid_state_name",
                "State name must be a non-empty string.",
                state_path,
            )
        ]
    if not isinstance(state_def, dict):
        return [
            _issue(
                "invalid_state", "State definition must be a JSON object.", state_path
            )
        ]
    issues = _check_allowed_keys(
        state_def, _STATE_ALLOWED_KEYS, state_path, "unknown_state_field"
    )
    issues.extend(_validate_state_components(state_name, state_def, state_path, env))
    issues.extend(_validate_state_routing(state_def, state_path, state_names, env))
    rules = state_def.get("rules", [])
    rules_path = join_json_pointer(state_path, "rules")
    if not isinstance(rules, list):
        issues.append(
            _issue("invalid_rules_list", "State 'rules' must be a list.", rules_path)
        )
        return issues
    seen_ids: set[str] = set()
    for index, atomic in enumerate(rules):
        issues.extend(
            _validate_atomic_rule(
                atomic, join_json_pointer(rules_path, index), seen_ids, env
            )
        )
    return issues


def _is_valid_edge_target(target: object, state_names: set[str]) -> bool:
    """
    Return True when ``target`` is a string matching a declared state name.
    """
    return isinstance(target, str) and target in state_names


def _extract_transition_targets(
    transitions: object,
    state_names: set[str],
) -> list[str]:
    """
    Collect valid target state names from a raw ``transitions`` array.
    """
    if not isinstance(transitions, list):
        return []
    return [
        entry["next"]  # type: ignore[misc]  # checked with isinstance and _is_valid_edge_target
        for entry in transitions
        if isinstance(entry, dict)
        and _is_valid_edge_target(entry.get("next"), state_names)
    ]


def _collect_state_edges(
    state_def: object,
    state_names: set[str],
) -> list[str]:
    """
    Extract valid outgoing state names referenced by ``next`` and ``transitions``.
    """
    if not isinstance(state_def, dict):
        return []
    targets = _extract_transition_targets(state_def.get("transitions"), state_names)
    next_state = state_def.get("next")
    if _is_valid_edge_target(next_state, state_names):
        targets.append(next_state)  # type: ignore[arg-type]  # checked by _is_valid_edge_target
    return targets


def _reachable_states(
    initial_state: str,
    states: Mapping[str, JSONValue],
) -> set[str]:
    """
    Return all state names reachable from ``initial_state`` via breadth-first search.
    """
    state_names = set(states)
    visited: set[str] = {initial_state}
    queue: deque[str] = deque([initial_state])
    while queue:
        current = queue.popleft()
        for target in _collect_state_edges(states[current], state_names):
            if target not in visited:
                visited.add(target)
                queue.append(target)
    return visited


def _has_reachable_terminal(
    visited: set[str],
    states: Mapping[str, JSONValue],
) -> bool:
    """
    Return True when at least one reachable state sets ``terminal: true``.
    """
    return any(
        isinstance(states[name], dict) and states[name].get("terminal") is True  # type: ignore[union-attr]  # checked with isinstance
        for name in visited
    )


def _validate_graph(
    initial_state: object,
    states: Mapping[str, JSONValue],
) -> list[ValidationIssue]:
    """
    Validate reachability from ``initial_state`` and existence of a reachable terminal state.
    """
    state_names = set(states)
    if not isinstance(initial_state, str) or initial_state not in state_names:
        return []
    visited = _reachable_states(initial_state, states)
    issues: list[ValidationIssue] = [
        _issue(
            "unreachable_state",
            f"State '{name}' is not reachable from initial_state '{initial_state}'.",
            join_json_pointer("/rule/states", name),
        )
        for name in sorted(state_names - visited)
    ]
    if not _has_reachable_terminal(visited, states):
        issues.append(
            _issue(
                "missing_terminal_state",
                "Workflow must have at least one terminal state reachable from initial_state.",
                "/rule/states",
            )
        )
    return issues


def _validate_states_section(
    rule: Mapping[str, JSONValue],
    env: _ValidationEnv,
) -> list[ValidationIssue]:
    """
    Validate ``initial_state``, every state definition, and workflow graph connectivity.
    """
    states = rule.get("states")
    if not isinstance(states, dict) or not states:
        return [
            _issue(
                "invalid_states",
                "'states' must be a non-empty JSON object.",
                "/rule/states",
            )
        ]
    state_names = set(states)
    issues: list[ValidationIssue] = []
    initial_state = rule.get("initial_state")
    if not _is_non_empty_str(initial_state):
        issues.append(
            _issue(
                "invalid_initial_state",
                "'initial_state' must be a non-empty state name.",
                "/rule/initial_state",
            )
        )
    elif str(initial_state) not in state_names:
        issues.append(
            _issue(
                "unknown_initial_state",
                f"Initial state '{initial_state}' does not exist.",
                "/rule/initial_state",
            )
        )
    for state_name, state_def in states.items():
        issues.extend(_validate_state(state_name, state_def, state_names, env))
    issues.extend(_validate_graph(initial_state, states))
    return issues


def _build_env(
    *,
    action_registry: Registry[BaseAction] | None,
    inference_registry: Registry[BaseInferenceStrategy] | None,
    transition_registry: Registry[BaseTransitionPolicy] | None,
    conflict_registry: Registry[BaseConflictPolicy] | None,
    expression_engine: ExpressionEngine | None,
    schema_validator: JSONSchemaValidator | None,
    hard_limits: ExecutionLimits,
) -> _ValidationEnv:
    """
    Resolve default registries and helpers when optional overrides are omitted.
    """
    return _ValidationEnv(
        actions=build_default_action_registry(freeze=True)
        if action_registry is None
        else action_registry,
        inference=build_default_inference_registry(freeze=True)
        if inference_registry is None
        else inference_registry,
        transitions=build_default_transition_registry(freeze=True)
        if transition_registry is None
        else transition_registry,
        conflicts=build_default_conflict_policy_registry(freeze=True)
        if conflict_registry is None
        else conflict_registry,
        expressions=ExpressionEngine()
        if expression_engine is None
        else expression_engine,
        schemas=JSONSchemaValidator(json_limits=hard_limits.to_json_limits())
        if schema_validator is None
        else schema_validator,
        hard_limits=hard_limits,
    )


def validate_definition(
    *,
    rule: Mapping[str, JSONValue],
    config: Mapping[str, JSONValue],
    input_schema: Mapping[str, JSONValue],
    output_schema: Mapping[str, JSONValue],
    action_registry: Registry[BaseAction] | None = None,
    inference_registry: Registry[BaseInferenceStrategy] | None = None,
    transition_registry: Registry[BaseTransitionPolicy] | None = None,
    conflict_registry: Registry[BaseConflictPolicy] | None = None,
    expression_engine: ExpressionEngine | None = None,
    schema_validator: JSONSchemaValidator | None = None,
    hard_limits: ExecutionLimits = DEFAULT_EXECUTION_LIMITS,
) -> list[ValidationIssue]:
    """
    Validate a rule DSL definition, config, and input/output schemas.

    Collects independent structural, schema, registry component, expression,
    path, limit-override, and graph diagnostics without mutating inputs.

    Args:
        rule (Mapping[str, JSONValue]): Rule DSL document to validate.
        config (Mapping[str, JSONValue]): Static read-only configuration object.
        input_schema (Mapping[str, JSONValue]): Draft 2020-12 input schema.
        output_schema (Mapping[str, JSONValue]): Draft 2020-12 output schema.
        action_registry (Registry[BaseAction] | None, optional): Action registry.
            Defaults to a fresh frozen default registry.
        inference_registry (Registry[BaseInferenceStrategy] | None, optional):
            Inference strategy registry. Defaults to default frozen registry.
        transition_registry (Registry[BaseTransitionPolicy] | None, optional):
            Transition policy registry. Defaults to default frozen registry.
        conflict_registry (Registry[BaseConflictPolicy] | None, optional):
            Conflict policy registry. Defaults to default frozen registry.
        expression_engine (ExpressionEngine | None, optional): Expression compiler.
            Defaults to a fresh ``ExpressionEngine()``.
        schema_validator (JSONSchemaValidator | None, optional): Schema compiler.
            Defaults to a validator using ``hard_limits`` JSON bounds.
        hard_limits (ExecutionLimits, optional): Hard caps that rule-level limits
            cannot loosen. Defaults to ``DEFAULT_EXECUTION_LIMITS``.

    Returns:
        list[ValidationIssue]: Collected RFC 6901 JSON Pointer diagnostics.
            Empty list means the definition is valid.
    """
    env = _build_env(
        action_registry=action_registry,
        inference_registry=inference_registry,
        transition_registry=transition_registry,
        conflict_registry=conflict_registry,
        expression_engine=expression_engine,
        schema_validator=schema_validator,
        hard_limits=hard_limits,
    )
    issues: list[ValidationIssue] = []
    rule_issues = _validate_json_object(
        rule, "/rule", env, code="invalid_rule_type", label="Rule definition"
    )
    issues.extend(rule_issues)
    if not rule_issues:
        with use_json_limits(env.hard_limits.to_json_limits()):
            issues.extend(_validate_top_level_fields(rule, env))
            issues.extend(_validate_states_section(rule, env))
    issues.extend(
        _validate_json_object(
            config, "/config", env, code="invalid_config_type", label="Config"
        )
    )
    issues.extend(_validate_schema(input_schema, "/input_schema", env))
    issues.extend(_validate_schema(output_schema, "/output_schema", env))
    return issues
