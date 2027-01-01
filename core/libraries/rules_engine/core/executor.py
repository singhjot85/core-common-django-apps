"""
State-machine workflow executor for Core Engine 2.

Executes immutable ``CompiledRule`` plans using fresh per-invocation memory,
budget, conflict journal, context, and bounded trace collector instances.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.actions.builtins import (
    build_default_action_registry,
)
from core.libraries.rules_engine.core.budget import (
    ExecutionBudget,
    ExecutionLimitsOverride,
)
from core.libraries.rules_engine.core.conflicts.policies import (
    build_default_conflict_policy_registry,
)
from core.libraries.rules_engine.core.context import ExecutionContext
from core.libraries.rules_engine.core.exceptions import (
    InputValidationError,
    OutputValidationError,
    RuleEngineError,
)
from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
from core.libraries.rules_engine.core.inference.strategies import (
    build_default_inference_registry,
)
from core.libraries.rules_engine.core.memory.working_memory import WorkingMemory
from core.libraries.rules_engine.core.mutations.manager import MutationManager
from core.libraries.rules_engine.core.schemas.validator import (
    JSONSchemaValidator,
    SchemaLimits,
)
from core.libraries.rules_engine.core.tracing.collector import (
    TraceCollector,
    TraceEvent,
    TraceLevel,
)
from core.libraries.rules_engine.core.transitions.policies import (
    build_default_transition_registry,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from core.libraries.rules_engine.core.actions.base import BaseAction
    from core.libraries.rules_engine.core.budget import ExecutionLimits
    from core.libraries.rules_engine.core.compiler import CompiledRule
    from core.libraries.rules_engine.core.conflicts.base import BaseConflictPolicy
    from core.libraries.rules_engine.core.inference.base import BaseInferenceStrategy
    from core.libraries.rules_engine.core.registries.registry import Registry
    from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy
    from core.libraries.rules_engine.core.types import JSONValue


@dataclass(frozen=True)
class ExecutionResult:
    """
    Immutable result envelope returned after a workflow finishes successfully.

    Attributes:
        output (dict[str, JSONValue]): Isolated deep copy of validated output data.
        final_state (str): Terminal state name where execution completed.
        states_visited (tuple[str, ...]): Ordered sequence of entered state names.
        counters (dict[str, int]): Consumed budget counter totals.
        trace (tuple[TraceEvent, ...]): Bounded diagnostic events for this run.
        trace_truncated (bool): True when event count or byte caps truncated trace.
    """

    output: dict[str, JSONValue]
    final_state: str
    states_visited: tuple[str, ...]
    counters: dict[str, int]
    trace: tuple[TraceEvent, ...]
    trace_truncated: bool


def _attach_trace_details(
    exc: RuleEngineError,
    trace: TraceCollector,
    states_visited: list[str],
) -> None:
    """
    Attach bounded trace metadata to a failing ``RuleEngineError``.

    Omits raw trace entries when tracing is ``OFF`` to avoid extra overhead.
    """
    trace.record(
        "execution_failed",
        state=states_visited[-1] if states_visited else None,
        data={"code": exc.code},
    )
    details: dict[str, JSONValue] = {} if exc.details is None else dict(exc.details)
    details["trace_truncated"] = trace.truncated
    details["states_visited"] = list(states_visited)
    if trace.level != TraceLevel.OFF:
        details["trace"] = [event.to_dict() for event in trace.snapshot()]
    exc.details = details


def _validate_payload(
    validator: JSONSchemaValidator,
    compiled: CompiledRule,
    payload: Mapping[str, JSONValue],
) -> dict[str, JSONValue]:
    """
    Validate invocation payload as a JSON object conforming to ``input_schema``.
    """
    if not isinstance(payload, Mapping):
        raise InputValidationError(
            "Invocation payload must be a JSON object.",
            code="invalid_input_type",
        )
    payload_dict = dict(payload)
    validator.validate(
        compiled.input_schema,
        payload_dict,
        path="/input",
        error_cls=InputValidationError,
    )
    return payload_dict


class WorkflowExecutor:
    """
    Execute immutable ``CompiledRule`` plans with isolated per-run state.
    """

    def __init__(
        self,
        *,
        action_registry: Registry[BaseAction] | None = None,
        inference_registry: Registry[BaseInferenceStrategy] | None = None,
        transition_registry: Registry[BaseTransitionPolicy] | None = None,
        conflict_registry: Registry[BaseConflictPolicy] | None = None,
        expression_engine: ExpressionEngine | None = None,
        schema_limits: SchemaLimits | None = None,
    ) -> None:
        """
        Bind frozen registries and expression engine shared across invocations.

        Args:
            action_registry (Registry[BaseAction] | None, optional): Action registry.
            inference_registry (Registry[BaseInferenceStrategy] | None, optional):
                Inference strategy registry.
            transition_registry (Registry[BaseTransitionPolicy] | None, optional):
                Transition policy registry.
            conflict_registry (Registry[BaseConflictPolicy] | None, optional):
                Conflict policy registry.
            expression_engine (ExpressionEngine | None, optional): Expression engine.
            schema_limits (SchemaLimits | None, optional): Schema limits carried
                into per-run validators. Defaults to ``SchemaLimits()``.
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
        self._schema_limits = SchemaLimits() if schema_limits is None else schema_limits

    def run(
        self,
        compiled: CompiledRule,
        payload: Mapping[str, JSONValue],
        *,
        limits: ExecutionLimitsOverride | Mapping[str, JSONValue] | None = None,
        trace_level: TraceLevel = TraceLevel.OFF,
        trace_redactor: Callable[[dict[str, JSONValue]], dict[str, JSONValue]]
        | None = None,
    ) -> ExecutionResult:
        """
        Execute ``compiled`` against ``payload`` inside fresh isolated runtime state.

        Side effects:
        - Never mutates ``compiled`` or ``payload``.
        - Enforces cooperative budgets and bounded trace recording in memory only.

        Args:
            compiled (CompiledRule): Immutable compiled workflow plan.
            payload (Mapping[str, JSONValue]): Invocation input JSON object.
            limits (ExecutionLimitsOverride | Mapping[str, JSONValue] | None, optional):
                Tightening-only per-run limit overrides. Defaults to None.
            trace_level (TraceLevel, optional): Trace verbosity level. Defaults
                to ``TraceLevel.OFF``.
            trace_redactor (Callable | None, optional): Optional hook redacting
                trace event payload dicts. Defaults to None.

        Returns:
            ExecutionResult: Validated output, final state, counters, and trace.

        Raises:
            InvalidDefinitionError: Per-run ``limits`` attempts to loosen a cap.
            RuleEngineError: Typed validation, expression, action, conflict,
                transition, or budget failure with bounded trace attached in
                ``exc.details``.
        """
        effective_limits: ExecutionLimits = compiled.limits.tighten(limits)
        trace = TraceCollector(
            level=trace_level,
            max_events=effective_limits.max_trace_events,
            max_bytes=effective_limits.max_trace_bytes,
            redactor=trace_redactor,
        )
        budget = ExecutionBudget(effective_limits)
        validator = JSONSchemaValidator(
            schema_limits=self._schema_limits,
            json_limits=effective_limits.to_json_limits(),
        )
        states_visited: list[str] = []
        try:
            payload_dict = _validate_payload(validator, compiled, payload)
            context = self._create_context(compiled, payload_dict, budget, trace)
            final_state = self._run_state_loop(compiled, context, states_visited)
            output = context.output_snapshot()
            budget.checkpoint()
            budget.check_value(output)
            validator.validate(
                compiled.output_schema,
                output,
                path="/output",
                error_cls=OutputValidationError,
            )
            trace.record(
                "execution_completed",
                state=final_state,
                data={"visits": len(states_visited)},
            )
            return ExecutionResult(
                output=output,
                final_state=final_state,
                states_visited=tuple(states_visited),
                counters=budget.snapshot(),
                trace=trace.snapshot(),
                trace_truncated=trace.truncated,
            )
        except RuleEngineError as exc:
            _attach_trace_details(exc, trace, states_visited)
            raise

    def _create_context(
        self,
        compiled: CompiledRule,
        payload: Mapping[str, JSONValue],
        budget: ExecutionBudget,
        trace: TraceCollector,
    ) -> ExecutionContext:
        """
        Allocate isolated working memory, mutation manager, and execution context.
        """
        memory = WorkingMemory(
            payload,
            compiled.config_copy(),
            compiled.defaults_copy(),
            json_limits=budget.limits.to_json_limits(),
        )
        policy = self._conflicts.resolve(compiled.conflict_policy)
        mutations = MutationManager(
            memory,
            policy,
            budget,
            trace,
            policy_name=compiled.conflict_policy,
        )
        return ExecutionContext(
            compiled=compiled,
            memory=memory,
            budget=budget,
            mutations=mutations,
            expressions=self._expressions,
            action_registry=self._actions,
            trace=trace,
        )

    def _run_state_loop(
        self,
        compiled: CompiledRule,
        context: ExecutionContext,
        states_visited: list[str],
    ) -> str:
        """
        Advance through workflow states until a terminal state finishes.
        """
        state_name = compiled.initial_state
        while True:
            state = compiled.states[state_name]
            effective_policy_name = (
                state.conflict_policy
                if state.conflict_policy is not None
                else compiled.conflict_policy
            )
            effective_policy = self._conflicts.resolve(effective_policy_name)
            context.enter_state(
                state_name,
                conflict_policy=effective_policy,
                conflict_policy_name=effective_policy_name,
            )
            states_visited.append(state_name)
            strategy = self._inference.resolve(state.strategy)
            strategy.execute(state, context)
            if state.terminal:
                return state_name
            policy = self._transitions.resolve(state.transition_policy)
            state_name = policy.resolve(state, context)
