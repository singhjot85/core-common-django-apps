"""
Immutable workflow plan dataclasses and ``RuleCompiler`` for Core Engine 2.

Compiles validated DSL definitions into frozen, state-free plans that can be
safely reused concurrently across threads and invocations.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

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
from core.libraries.rules_engine.core.exceptions import InvalidDefinitionError
from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
from core.libraries.rules_engine.core.inference.strategies import (
    DEFAULT_INFERENCE_STRATEGY,
    build_default_inference_registry,
)
from core.libraries.rules_engine.core.schemas.validator import (
    CompiledSchema,
    JSONSchemaValidator,
)
from core.libraries.rules_engine.core.transitions.policies import (
    DEFAULT_TRANSITION_POLICY,
    build_default_transition_registry,
)
from core.libraries.rules_engine.core.validation.dsl import validate_definition

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.actions.base import BaseAction, CompiledAction
    from core.libraries.rules_engine.core.conflicts.base import BaseConflictPolicy
    from core.libraries.rules_engine.core.expressions.compiler import (
        CompiledExpression,
    )
    from core.libraries.rules_engine.core.inference.base import BaseInferenceStrategy
    from core.libraries.rules_engine.core.registries.registry import Registry
    from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy
    from core.libraries.rules_engine.core.types import JSONValue


@dataclass(frozen=True)
class CompiledTransition:
    """
    Immutable transition edge linking a state to its next state.

    Attributes:
        when (CompiledExpression | None): Guard expression returning a boolean,
            or None for a trailing unconditional fallback transition.
        next_state (str): Destination state name when matched.
    """

    when: CompiledExpression | None
    next_state: str


@dataclass(frozen=True)
class CompiledAtomicRule:
    """
    Immutable compiled atomic rule evaluated inside a state.

    Attributes:
        id (str): Unique rule identifier within the state.
        priority (int): Higher values run before lower values.
        when (CompiledExpression | None): Optional guard expression; None means
            the rule matches unconditionally.
        then (tuple[CompiledAction, ...]): Ordered actions to run on match.
    """

    id: str
    priority: int
    when: CompiledExpression | None
    then: tuple[CompiledAction, ...]


@dataclass(frozen=True)
class CompiledState:
    """
    Immutable compiled workflow state with rules sorted by priority descending.

    Attributes:
        name (str): Unique state identifier.
        strategy (str): Registered inference strategy ID.
        transition_policy (str): Registered transition policy ID.
        rules (tuple[CompiledAtomicRule, ...]): Rules sorted stably by descending
            priority (declaration order breaks ties).
        transitions (tuple[CompiledTransition, ...]): Ordered transition edges.
        next_state (str | None): Unconditional next state name.
        terminal (bool): True when entering this state concludes the workflow.
        conflict_policy (str | None): Optional state-level conflict policy
            override; None inherits rule-level ``conflict_policy``.
    """

    name: str
    strategy: str
    transition_policy: str
    rules: tuple[CompiledAtomicRule, ...]
    transitions: tuple[CompiledTransition, ...]
    next_state: str | None
    terminal: bool
    conflict_policy: str | None = None


@dataclass(frozen=True)
class CompiledRule:
    """
    Immutable, concurrency-safe compiled workflow plan with zero runtime state.

    Attributes:
        dsl_version (int): Validated DSL schema version.
        initial_state (str): Starting state name.
        conflict_policy (str): Registered conflict policy ID.
        states (Mapping[str, CompiledState]): Read-only map of state plans.
        config (Mapping[str, JSONValue]): Read-only top-level copy of static config.
        defaults (Mapping[str, JSONValue]): Read-only top-level copy of initial
            ``facts`` and ``output`` namespaces.
        limits (ExecutionLimits): Hard caps already tightened by rule-level limits.
        input_schema (CompiledSchema): Compiled Draft 2020-12 input schema.
        output_schema (CompiledSchema): Compiled Draft 2020-12 output schema.
    """

    dsl_version: int
    initial_state: str
    conflict_policy: str
    states: Mapping[str, CompiledState]
    config: Mapping[str, JSONValue]
    defaults: Mapping[str, JSONValue]
    limits: ExecutionLimits
    input_schema: CompiledSchema
    output_schema: CompiledSchema

    def __post_init__(self) -> None:
        """
        Wrap mappings in ``MappingProxyType`` and deep-copy mutable JSON payloads.
        """
        object.__setattr__(self, "states", MappingProxyType(dict(self.states)))
        object.__setattr__(
            self, "config", MappingProxyType(copy.deepcopy(dict(self.config)))
        )
        object.__setattr__(
            self, "defaults", MappingProxyType(copy.deepcopy(dict(self.defaults)))
        )

    def config_copy(self) -> dict[str, JSONValue]:
        """
        Return a fresh isolated deep copy of the compiled ``config`` object.

        Returns:
            dict[str, JSONValue]: Mutable deep copy safe for ``WorkingMemory``.
        """
        return copy.deepcopy(dict(self.config))

    def defaults_copy(self) -> dict[str, JSONValue]:
        """
        Return a fresh isolated deep copy of compiled ``defaults``.

        Returns:
            dict[str, JSONValue]: Mutable deep copy safe for ``WorkingMemory``.
        """
        return copy.deepcopy(dict(self.defaults))


class RuleCompiler:
    """
    Validate and compile declarative workflow DSL definitions into ``CompiledRule``.
    """

    def __init__(
        self,
        *,
        action_registry: Registry[BaseAction] | None = None,
        inference_registry: Registry[BaseInferenceStrategy] | None = None,
        transition_registry: Registry[BaseTransitionPolicy] | None = None,
        conflict_registry: Registry[BaseConflictPolicy] | None = None,
        expression_engine: ExpressionEngine | None = None,
        schema_validator: JSONSchemaValidator | None = None,
        hard_limits: ExecutionLimits = DEFAULT_EXECUTION_LIMITS,
    ) -> None:
        """
        Bind registries, compilers, and hard execution limits.

        Args:
            action_registry (Registry[BaseAction] | None, optional): Action registry.
            inference_registry (Registry[BaseInferenceStrategy] | None, optional):
                Inference strategy registry.
            transition_registry (Registry[BaseTransitionPolicy] | None, optional):
                Transition policy registry.
            conflict_registry (Registry[BaseConflictPolicy] | None, optional):
                Conflict policy registry.
            expression_engine (ExpressionEngine | None, optional): Expression engine.
            schema_validator (JSONSchemaValidator | None, optional): Schema validator.
            hard_limits (ExecutionLimits, optional): Maximum allowed execution limits.
        """
        self._actions = (
            build_default_action_registry(freeze=True)
            if action_registry is None
            else action_registry
        )
        self._inference = (
            build_default_inference_registry(freeze=True)
            if inference_registry is None
            else inference_registry
        )
        self._transitions = (
            build_default_transition_registry(freeze=True)
            if transition_registry is None
            else transition_registry
        )
        self._conflicts = (
            build_default_conflict_policy_registry(freeze=True)
            if conflict_registry is None
            else conflict_registry
        )
        self._expressions = (
            ExpressionEngine() if expression_engine is None else expression_engine
        )
        self._schemas = (
            JSONSchemaValidator(json_limits=hard_limits.to_json_limits())
            if schema_validator is None
            else schema_validator
        )
        self._hard_limits = hard_limits

    def compile(
        self,
        *,
        rule: Mapping[str, JSONValue],
        config: Mapping[str, JSONValue],
        input_schema: Mapping[str, JSONValue],
        output_schema: Mapping[str, JSONValue],
    ) -> CompiledRule:
        """
        Validate and compile a complete rule definition into an immutable plan.

        Args:
            rule (Mapping[str, JSONValue]): Rule DSL definition dictionary.
            config (Mapping[str, JSONValue]): Static read-only configuration.
            input_schema (Mapping[str, JSONValue]): Draft 2020-12 input schema.
            output_schema (Mapping[str, JSONValue]): Draft 2020-12 output schema.

        Returns:
            CompiledRule: Frozen, reusable compiled workflow plan.

        Raises:
            InvalidDefinitionError:
            - Any validation diagnostic is emitted; issues are attached on ``exc.issues``.
        """
        issues = validate_definition(
            rule=rule,
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
            action_registry=self._actions,
            inference_registry=self._inference,
            transition_registry=self._transitions,
            conflict_registry=self._conflicts,
            expression_engine=self._expressions,
            schema_validator=self._schemas,
            hard_limits=self._hard_limits,
        )
        if issues:
            raise InvalidDefinitionError(
                f"Rule definition failed validation with {len(issues)} issue(s).",
                code="invalid_definition",
                issues=issues,
            )
        raw_states = rule["states"]
        assert isinstance(raw_states, dict)
        compiled_states = {
            name: self._compile_state(name, state_def)  # type: ignore[arg-type]  # validated above
            for name, state_def in raw_states.items()
        }
        raw_defaults = rule.get("defaults")
        defaults: dict[str, JSONValue] = (
            {
                "facts": copy.deepcopy(raw_defaults.get("facts", {})),
                "output": copy.deepcopy(raw_defaults.get("output", {})),
            }
            if isinstance(raw_defaults, dict)
            else {"facts": {}, "output": {}}
        )
        raw_limits = rule.get("limits")
        effective_limits = self._hard_limits.tighten(
            raw_limits if isinstance(raw_limits, dict) else None,
            base_path="/rule/limits",
        )
        return CompiledRule(
            dsl_version=int(rule["dsl_version"]),  # type: ignore[arg-type]  # validated as int 1
            initial_state=str(rule["initial_state"]),
            conflict_policy=str(rule.get("conflict_policy", DEFAULT_CONFLICT_POLICY)),
            states=compiled_states,
            config=copy.deepcopy(dict(config)),
            defaults=defaults,
            limits=effective_limits,
            input_schema=self._schemas.compile(input_schema),
            output_schema=self._schemas.compile(output_schema),
        )

    def _compile_state(
        self,
        name: str,
        raw: Mapping[str, JSONValue],
    ) -> CompiledState:
        """
        Compile one validated state with rules stably sorted by descending priority.
        """
        raw_rules = raw.get("rules", [])
        assert isinstance(raw_rules, list)
        compiled_rules = [
            self._compile_atomic_rule(item)  # type: ignore[arg-type]  # validated above
            for item in raw_rules
        ]
        compiled_rules.sort(key=lambda item: item.priority, reverse=True)
        raw_transitions = raw.get("transitions", [])
        assert isinstance(raw_transitions, list)
        compiled_transitions = tuple(
            CompiledTransition(
                when=(
                    self._expressions.compile(str(entry["when"]))  # type: ignore[index]  # validated dict
                    if isinstance(entry, dict) and "when" in entry
                    else None
                ),
                next_state=str(entry["next"]),  # type: ignore[index]  # validated dict
            )
            for entry in raw_transitions
        )
        next_raw = raw.get("next")
        conflict_raw = raw.get("conflict_policy")
        return CompiledState(
            name=name,
            strategy=str(raw.get("strategy", DEFAULT_INFERENCE_STRATEGY)),
            transition_policy=str(
                raw.get("transition_policy", DEFAULT_TRANSITION_POLICY)
            ),
            rules=tuple(compiled_rules),
            transitions=compiled_transitions,
            next_state=str(next_raw) if isinstance(next_raw, str) else None,
            terminal=bool(raw.get("terminal", False)),
            conflict_policy=str(conflict_raw)
            if isinstance(conflict_raw, str)
            else None,
        )

    def _compile_atomic_rule(
        self,
        raw: Mapping[str, JSONValue],
    ) -> CompiledAtomicRule:
        """
        Compile one validated atomic rule and all of its ordered actions.
        """
        when_raw = raw.get("when")
        when_expr = (
            self._expressions.compile(str(when_raw))
            if isinstance(when_raw, str)
            else None
        )
        raw_actions = raw["then"]
        assert isinstance(raw_actions, list)
        compiled_actions = tuple(
            self._actions.resolve(str(action_def["action"])).compile(  # type: ignore[index]  # validated dict
                action_def,  # type: ignore[arg-type]  # validated dict
                expressions=self._expressions,
            )
            for action_def in raw_actions
        )
        priority_raw = raw.get("priority", 0)
        return CompiledAtomicRule(
            id=str(raw["id"]),
            priority=int(priority_raw),  # type: ignore[arg-type]  # validated int
            when=when_expr,
            then=compiled_actions,
        )
