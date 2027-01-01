"""
Execution and action context facades for Core Engine 2.

``ActionContext`` exposes only controlled reads, expression evaluation,
policy-checked mutations, and trace recording to registered actions so actions
never access ``WorkingMemory`` internals directly.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.budget import BUDGET_STATE_VISITS
from core.libraries.rules_engine.core.conflicts.base import MISSING
from core.libraries.rules_engine.core.exceptions import (
    ExpressionEvaluationError,
    PathNotFoundError,
)
from core.libraries.rules_engine.core.tracing.collector import TraceLevel

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.actions.base import BaseAction
    from core.libraries.rules_engine.core.budget import ExecutionBudget
    from core.libraries.rules_engine.core.compiler import CompiledRule
    from core.libraries.rules_engine.core.conflicts.base import (
        BaseConflictPolicy,
        MutationDecision,
        _MissingType,
    )
    from core.libraries.rules_engine.core.expressions.compiler import (
        CompiledExpression,
    )
    from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
    from core.libraries.rules_engine.core.memory.working_memory import (
        ReadOnlyMemoryView,
        WorkingMemory,
    )
    from core.libraries.rules_engine.core.mutations.manager import MutationManager
    from core.libraries.rules_engine.core.registries.registry import Registry
    from core.libraries.rules_engine.core.tracing.collector import TraceCollector
    from core.libraries.rules_engine.core.types import JSONObject, JSONValue, Path


def resolve_delete_scope(context: ActionContext, target: Path) -> Path:
    """
    Return the conflict scope path for deleting ``target``.

    Deleting an element from a list shifts subsequent indices, so list
    deletions record conflicts at the containing list scope. Object key
    deletions stay scoped to ``target``.

    Args:
        context (ActionContext): Action facade providing isolated reads.
        target (Path): Canonical deletion target path (length >= 2).

    Returns:
        Path: Containing list path for list element deletes, otherwise ``target``.

    Raises:
        PathNotFoundError: Parent container does not exist.
        PathResolutionError: Parent path is malformed or traverses a non-container.
    """
    parent_path = target[:-1]
    parent = context.read(parent_path)
    if isinstance(parent, list):
        return parent_path
    return target


class ActionContext:
    """
    Restricted per-action facade shielding working memory internals.

    Actions read isolated copies, evaluate compiled expressions, and request
    writes or deletes solely through ``MutationManager``.
    """

    def __init__(
        self,
        *,
        memory: WorkingMemory,
        mutations: MutationManager,
        budget: ExecutionBudget,
        expressions: ExpressionEngine,
        trace: TraceCollector,
        state: str,
        rule_id: str,
        action_name: str,
        action_index: int | None = None,
    ) -> None:
        """
        Bind runtime collaborators for a single action execution.

        Args:
            memory (WorkingMemory): Backing per-invocation working memory.
            mutations (MutationManager): Policy-aware mutation gateway.
            budget (ExecutionBudget): Active cooperative execution budget.
            expressions (ExpressionEngine): Expression evaluator facade.
            trace (TraceCollector): Active bounded trace collector.
            state (str): Name of the executing state.
            rule_id (str): Identifier of the executing atomic rule.
            action_name (str): Registered identifier of the executing action.
            action_index (int | None, optional): Zero-based index within the
                rule's ``then`` list for trace correlation. Defaults to None.
        """
        self._memory = memory
        self._read_only = memory.as_read_only()
        self._mutations = mutations
        self._budget = budget
        self._expressions = expressions
        self._trace = trace
        self._state = state
        self._rule_id = rule_id
        self._action_name = action_name
        self._action_index = action_index

    @property
    def state(self) -> str:
        """
        Return the active state name.
        """
        return self._state

    @property
    def rule_id(self) -> str:
        """
        Return the active atomic rule ID.
        """
        return self._rule_id

    @property
    def action_name(self) -> str:
        """
        Return the registered action name currently executing.
        """
        return self._action_name

    @property
    def action_index(self) -> int | None:
        """
        Return the zero-based action index within the active rule, if known.
        """
        return self._action_index

    @property
    def budget(self) -> ExecutionBudget:
        """
        Return the active ``ExecutionBudget``.
        """
        return self._budget

    @property
    def read_only_memory(self) -> ReadOnlyMemoryView:
        """
        Return a read-only facade over working memory.
        """
        return self._read_only

    def read(self, path: Path | str) -> JSONValue:
        """
        Return an isolated deep copy of the value at ``path``.

        Args:
            path (Path | str): Token tuple or string path.

        Returns:
            JSONValue: Deep copy of the stored value.

        Raises:
            PathNotFoundError: Key or index does not exist.
            PathResolutionError: Path is invalid or traverses a non-container.
        """
        return self._memory.read(path)

    def read_or_missing(self, path: Path | str) -> JSONValue | _MissingType:
        """
        Return the value at ``path`` or ``MISSING`` when the target is absent.

        Args:
            path (Path | str): Token tuple or string path.

        Returns:
            JSONValue | _MissingType: Deep copy of value, or ``MISSING``.

        Raises:
            PathResolutionError: Path is invalid or traverses a non-container.
        """
        try:
            return self._memory.read(path)
        except PathNotFoundError:
            return MISSING

    def evaluate(self, expression: CompiledExpression) -> JSONValue:
        """
        Evaluate a compiled expression against read-only memory and the budget.

        Args:
            expression (CompiledExpression): Pre-compiled expression AST.

        Returns:
            JSONValue: Resulting JSON-compatible value.

        Raises:
            ExecutionLimitExceeded: Expression or budget limits exceeded.
            ExpressionEvaluationError: Runtime type or arithmetic failure.
            PathNotFoundError: Referenced path is absent.
            PathResolutionError: Attribute or subscript type mismatch.
        """
        return self._expressions.evaluate(
            expression,
            self._read_only,
            budget=self._budget,
        )

    def write(
        self,
        path: Path,
        value: JSONValue,
        *,
        scope_path: Path | None = None,
    ) -> MutationDecision:
        """
        Submit a policy-checked write through ``MutationManager``.

        Args:
            path (Path): Target path inside ``facts`` or ``output``.
            value (JSONValue): New JSON-compatible value to store.
            scope_path (Path | None, optional): Conflict scope if broader than
                ``path``. Defaults to None.

        Returns:
            MutationDecision: ``APPLY`` or ``SKIP`` (``REJECT`` raises).
        """
        return self._mutations.write(
            state=self._state,
            rule_id=self._rule_id,
            action=self._action_name,
            path=path,
            value=value,
            scope_path=scope_path,
            action_index=self._action_index,
        )

    def delete(
        self,
        path: Path,
        *,
        scope_path: Path | None = None,
    ) -> MutationDecision:
        """
        Submit a policy-checked deletion through ``MutationManager``.

        Args:
            path (Path): Target path inside ``facts`` or ``output``.
            scope_path (Path | None, optional): Conflict scope (for list
                deletes, the containing list path). Defaults to None.

        Returns:
            MutationDecision: ``APPLY`` or ``SKIP`` (``REJECT`` raises).
        """
        return self._mutations.delete(
            state=self._state,
            rule_id=self._rule_id,
            action=self._action_name,
            path=path,
            scope_path=scope_path,
            action_index=self._action_index,
        )

    def record_trace(
        self,
        event: str,
        *,
        data: Mapping[str, JSONValue] | None = None,
        min_level: TraceLevel = TraceLevel.BASIC,
    ) -> None:
        """
        Record a bounded trace event attributed to this state and rule.

        Args:
            event (str): Stable event identifier.
            data (Mapping[str, JSONValue] | None, optional): Event metadata.
                Defaults to None.
            min_level (TraceLevel, optional): Minimum trace level. Defaults to
                ``TraceLevel.BASIC``.
        """
        self._trace.record(
            event,
            state=self._state,
            rule_id=self._rule_id,
            data=data,
            min_level=min_level,
        )


class ExecutionContext:
    """
    Per-invocation runtime context passed to inference strategies and transitions.

    Owns no shared state across invocations; each ``WorkflowExecutor.run()``
    constructs a fresh instance.
    """

    def __init__(
        self,
        *,
        compiled: CompiledRule,
        memory: WorkingMemory,
        budget: ExecutionBudget,
        mutations: MutationManager,
        expressions: ExpressionEngine,
        action_registry: Registry[BaseAction],
        trace: TraceCollector,
    ) -> None:
        """
        Bind all per-invocation runtime collaborators.

        Args:
            compiled (CompiledRule): Immutable compiled workflow plan.
            memory (WorkingMemory): Isolated working memory for this run.
            budget (ExecutionBudget): Active cooperative execution budget.
            mutations (MutationManager): Active mutation manager.
            expressions (ExpressionEngine): Expression evaluator facade.
            action_registry (Registry[BaseAction]): Active action registry.
            trace (TraceCollector): Active bounded trace collector.
        """
        self._compiled = compiled
        self._memory = memory
        self._read_only = memory.as_read_only()
        self._budget = budget
        self._mutations = mutations
        self._expressions = expressions
        self._action_registry = action_registry
        self._trace = trace
        self._current_state = compiled.initial_state
        self._visit_count = 0

    @property
    def compiled(self) -> CompiledRule:
        """
        Return the immutable ``CompiledRule`` being executed.
        """
        return self._compiled

    @property
    def read_only_memory(self) -> ReadOnlyMemoryView:
        """
        Return a read-only facade over working memory.
        """
        return self._read_only

    @property
    def budget(self) -> ExecutionBudget:
        """
        Return the active ``ExecutionBudget``.
        """
        return self._budget

    @property
    def action_registry(self) -> Registry[BaseAction]:
        """
        Return the registry used to resolve compiled actions.
        """
        return self._action_registry

    @property
    def trace(self) -> TraceCollector:
        """
        Return the active ``TraceCollector``.
        """
        return self._trace

    @property
    def current_state(self) -> str:
        """
        Return the name of the most recently entered state.
        """
        return self._current_state

    @property
    def visit_count(self) -> int:
        """
        Return the total number of state entries completed in this run.
        """
        return self._visit_count

    def enter_state(
        self,
        state_name: str,
        *,
        conflict_policy: BaseConflictPolicy | None = None,
        conflict_policy_name: str | None = None,
    ) -> None:
        """
        Charge a state visit, reset conflict history, and emit a trace event.

        Side effects:
        - Checks deadline and increments the ``state_visits`` budget counter.
        - Clears visit-local conflict history on ``MutationManager`` and
          updates the active conflict policy when supplied.
        - Emits ``state_entered`` to ``TraceCollector``.

        Args:
            state_name (str): Name of the state being entered.
            conflict_policy (BaseConflictPolicy | None, optional): Effective
                conflict policy for this state visit. Defaults to None.
            conflict_policy_name (str | None, optional): Registered ID of
                ``conflict_policy`` for diagnostics. Defaults to None.

        Raises:
            ExecutionLimitExceeded: ``max_state_visits`` or time cap reached.
        """
        self._budget.checkpoint()
        self._budget.consume(BUDGET_STATE_VISITS, 1)
        self._mutations.reset_visit(
            policy=conflict_policy,
            policy_name=conflict_policy_name,
        )
        self._current_state = state_name
        self._visit_count += 1
        self._trace.record(
            "state_entered",
            state=state_name,
            data={"visit": self._visit_count},
        )

    def evaluate_expression(self, expression: CompiledExpression) -> JSONValue:
        """
        Evaluate ``expression`` against read-only memory and the budget.

        Args:
            expression (CompiledExpression): Pre-compiled AST expression.

        Returns:
            JSONValue: Resulting JSON-compatible value.
        """
        return self._expressions.evaluate(
            expression,
            self._read_only,
            budget=self._budget,
        )

    def evaluate_condition(
        self,
        expression: CompiledExpression,
        *,
        rule_id: str | None = None,
    ) -> bool:
        """
        Evaluate ``expression`` and require a strict boolean outcome.

        Args:
            expression (CompiledExpression): Pre-compiled guard expression.
            rule_id (str | None, optional): Rule ID for error diagnostics.
                Defaults to None.

        Returns:
            bool: Boolean condition result.

        Raises:
            ExpressionEvaluationError:
            - Expression result is not a strict ``bool``.
        """
        result = self.evaluate_expression(expression)
        if not isinstance(result, bool):
            details: dict[str, JSONValue] = {"state": self._current_state}
            if rule_id is not None:
                details["rule_id"] = rule_id
            raise ExpressionEvaluationError(
                "Condition expression must evaluate to a boolean.",
                code="non_boolean_condition",
                details=details,
            )
        return result

    def action_context(
        self,
        *,
        state: str,
        rule_id: str,
        action_name: str,
        action_index: int | None = None,
    ) -> ActionContext:
        """
        Build a restricted ``ActionContext`` for executing one action.

        Args:
            state (str): Active state name.
            rule_id (str): Active atomic rule ID.
            action_name (str): Registered action identifier.
            action_index (int | None, optional): Zero-based action index in the
                rule's ``then`` list. Defaults to None.

        Returns:
            ActionContext: Scoped mutation facade for the action.
        """
        return ActionContext(
            memory=self._memory,
            mutations=self._mutations,
            budget=self._budget,
            expressions=self._expressions,
            trace=self._trace,
            state=state,
            rule_id=rule_id,
            action_name=action_name,
            action_index=action_index,
        )

    def output_snapshot(self) -> JSONObject:
        """
        Return a deep copy of the ``output`` namespace dictionary.

        Returns:
            JSONObject: Isolated copy of current output data.
        """
        return self._memory.read(("output",))  # type: ignore[return-value]  # namespace root is always a dict
