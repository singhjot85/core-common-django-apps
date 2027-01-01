"""
Policy-aware mutation manager maintaining a visit-local mutation journal.

Coordinates mutability checks, budget charges, conflict policy evaluation,
working memory writes/deletes, and bounded trace emission.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.budget import BUDGET_MUTATIONS
from core.libraries.rules_engine.core.conflicts.base import (
    MISSING,
    BaseConflictPolicy,
    Mutation,
    MutationDecision,
    _MissingType,
)
from core.libraries.rules_engine.core.exceptions import (
    ImmutableNamespaceError,
    MutationConflictError,
    PathNotFoundError,
)
from core.libraries.rules_engine.core.memory.paths import (
    MUTABLE_NAMESPACES,
    normalize_path,
)
from core.libraries.rules_engine.core.tracing.collector import TraceLevel

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.budget import ExecutionBudget
    from core.libraries.rules_engine.core.memory.working_memory import WorkingMemory
    from core.libraries.rules_engine.core.tracing.collector import TraceCollector
    from core.libraries.rules_engine.core.types import JSONValue, Path


def _require_mutable(path: Path) -> None:
    """
    Reject writes or deletes targeting read-only namespaces before conflict checks.
    """
    if path[0] not in MUTABLE_NAMESPACES:
        raise ImmutableNamespaceError(
            f"Namespace '{path[0]}' is read-only and cannot be mutated."
        )


def _format_path(path: Path) -> str:
    """
    Render a canonical token tuple as a safe readable path label for traces.
    """
    parts: list[str] = [str(path[0])]
    for segment in path[1:]:
        parts.append(f"[{segment}]" if isinstance(segment, int) else f".{segment}")
    return "".join(parts)


class MutationManager:
    """
    Central gateway for every working memory mutation during an invocation.

    Conflict history is scoped to the active state visit and cleared via
    ``reset_visit()`` whenever the workflow enters a state (including loop
    revisits). Working memory and trace persist across visits.
    """

    def __init__(
        self,
        memory: WorkingMemory,
        policy: BaseConflictPolicy,
        budget: ExecutionBudget,
        trace: TraceCollector,
        *,
        policy_name: str = "last_write_win",
    ) -> None:
        """
        Bind working memory, conflict policy, budget, and trace collector.

        Args:
            memory (WorkingMemory): Invocation working memory instance.
            policy (BaseConflictPolicy): Active conflict resolution policy.
            budget (ExecutionBudget): Active cooperative execution budget.
            trace (TraceCollector): Active bounded trace collector.
            policy_name (str, optional): Registered policy ID for diagnostics.
                Defaults to ``"last_write_win"``.
        """
        self._memory = memory
        self._policy = policy
        self._budget = budget
        self._trace = trace
        self._policy_name = policy_name
        self._history: list[Mutation] = []

    @property
    def history(self) -> tuple[Mutation, ...]:
        """
        Return an immutable snapshot of mutations applied during this visit.
        """
        return tuple(self._history)

    def reset_visit(
        self,
        *,
        policy: BaseConflictPolicy | None = None,
        policy_name: str | None = None,
    ) -> None:
        """
        Clear the visit-local conflict journal and optionally update the active policy.

        Side effects:
        - Empties the recorded mutation history without altering working memory
          or trace events.
        - Replaces the active conflict policy when ``policy`` is provided.

        Args:
            policy (BaseConflictPolicy | None, optional): Conflict policy for
                the entering state visit. Defaults to None (keeps current policy).
            policy_name (str | None, optional): Registered policy ID matching
                ``policy`` for diagnostics. Defaults to None.
        """
        self._history.clear()
        if policy is not None:
            self._policy = policy
        if policy_name is not None:
            self._policy_name = policy_name

    def _read_or_missing(self, path: Path) -> JSONValue | _MissingType:
        """
        Read ``path`` from memory or return ``MISSING`` when absent.
        """
        try:
            return self._memory.read(path)
        except PathNotFoundError:
            return MISSING

    def _resolve_decision(self, proposed: Mutation) -> MutationDecision:
        """
        Invoke the conflict policy and verify it returns a valid decision enum.
        """
        decision = self._policy.resolve(proposed, tuple(self._history))
        if not isinstance(decision, MutationDecision):
            raise MutationConflictError(
                "Conflict policy returned an invalid decision.",
                code="invalid_conflict_decision",
                details={"policy": self._policy_name},
            )
        return decision

    def _record_outcome(
        self,
        event: str,
        proposed: Mutation,
        decision: MutationDecision,
        *,
        action_index: int | None = None,
    ) -> None:
        """
        Emit a bounded trace event without dumping full memory values at BASIC level.
        """
        data: dict[str, JSONValue] = {
            "action": proposed.action,
            "operation": proposed.operation,
            "path": _format_path(proposed.path),
            "decision": decision.value,
            "policy": self._policy_name,
        }
        if action_index is not None:
            data["action_index"] = action_index
        if self._trace.is_debug:
            data["had_previous"] = not isinstance(proposed.previous_value, _MissingType)
            data["has_new_value"] = not isinstance(proposed.new_value, _MissingType)
            if not isinstance(proposed.new_value, _MissingType):
                data["new_value"] = proposed.new_value
        self._trace.record(
            event,
            state=proposed.state,
            rule_id=proposed.rule_id,
            data=data,
            min_level=TraceLevel.BASIC,
        )

    def _handle_non_apply(
        self,
        proposed: Mutation,
        decision: MutationDecision,
        *,
        action_index: int | None = None,
    ) -> None:
        """
        Trace a skipped mutation or trace-and-raise on a rejected conflict.
        """
        if decision == MutationDecision.SKIP:
            self._record_outcome(
                "mutation_skipped",
                proposed,
                decision,
                action_index=action_index,
            )
            return
        self._record_outcome(
            "mutation_rejected",
            proposed,
            decision,
            action_index=action_index,
        )
        raise MutationConflictError(
            f"Mutation conflict at '{_format_path(proposed.path)}' rejected by '{self._policy_name}'.",
            code="mutation_conflict",
            details={
                "state": proposed.state,
                "rule_id": proposed.rule_id,
                "action": proposed.action,
                "path": _format_path(proposed.path),
                "policy": self._policy_name,
            },
        )

    def write(
        self,
        *,
        state: str,
        rule_id: str,
        action: str,
        path: Path,
        value: JSONValue,
        scope_path: Path | None = None,
        action_index: int | None = None,
    ) -> MutationDecision:
        """
        Apply a policy-checked write to a mutable working memory path.

        Side effects:
        - Checks execution budget and JSON value limits.
        - Writes to ``WorkingMemory`` and appends to visit history when applied.
        - Emits a trace event describing the mutation outcome.

        Args:
            state (str): Active state name.
            rule_id (str): Atomic rule identifier issuing the write.
            action (str): Registered action name.
            path (Path): Target path to write inside ``facts`` or ``output``.
            value (JSONValue): New JSON-compatible value to store.
            scope_path (Path | None, optional): Conflict scope path if broader
                than ``path``. Defaults to None (uses ``path``).
            action_index (int | None, optional): Zero-based index of the
                action in the rule's ``then`` list for trace correlation.
                Defaults to None.

        Returns:
            MutationDecision: ``APPLY`` or ``SKIP`` (``REJECT`` raises).

        Raises:
            ImmutableNamespaceError: Target or scope path is read-only.
            MutationConflictError: Policy rejects the write or returns invalid enum.
            ExecutionLimitExceeded: Time, mutation, or JSON bounds are exceeded.
            PathNotFoundError: Parent container missing or list index out of range.
            PathResolutionError: Path syntax or container type mismatch.
        """
        target = normalize_path(path)
        scope = target if scope_path is None else normalize_path(scope_path)
        _require_mutable(target)
        _require_mutable(scope)
        self._budget.checkpoint()
        self._budget.check_value(value)
        proposed = Mutation(
            state=state,
            rule_id=rule_id,
            action=action,
            path=scope,
            previous_value=self._read_or_missing(target),
            new_value=value,
            operation="write",
        )
        decision = self._resolve_decision(proposed)
        if decision != MutationDecision.APPLY:
            self._handle_non_apply(proposed, decision, action_index=action_index)
            return decision
        self._budget.consume(BUDGET_MUTATIONS, 1)
        self._memory._write(target, value)
        self._history.append(proposed)
        self._record_outcome(
            "mutation_applied",
            proposed,
            decision,
            action_index=action_index,
        )
        return decision

    def delete(
        self,
        *,
        state: str,
        rule_id: str,
        action: str,
        path: Path,
        scope_path: Path | None = None,
        action_index: int | None = None,
    ) -> MutationDecision:
        """
        Apply a policy-checked deletion on a mutable working memory path.

        Side effects:
        - Checks execution budget.
        - Deletes from ``WorkingMemory`` and appends to visit history when applied.
        - Emits a trace event describing the mutation outcome.

        Args:
            state (str): Active state name.
            rule_id (str): Atomic rule identifier issuing the deletion.
            action (str): Registered action name.
            path (Path): Target path to remove inside ``facts`` or ``output``.
            scope_path (Path | None, optional): Conflict scope path (for list
                deletes, the containing list path). Defaults to None.
            action_index (int | None, optional): Zero-based index of the
                action in the rule's ``then`` list for trace correlation.
                Defaults to None.

        Returns:
            MutationDecision: ``APPLY`` or ``SKIP`` (``REJECT`` raises).

        Raises:
            ImmutableNamespaceError: Target or scope path is read-only.
            MutationConflictError: Policy rejects the delete or returns invalid enum.
            ExecutionLimitExceeded: Time or mutation limits are exceeded.
            PathNotFoundError: Target key, parent, or index does not exist.
            PathResolutionError: Path targets a root namespace or invalid container.
        """
        target = normalize_path(path)
        scope = target if scope_path is None else normalize_path(scope_path)
        _require_mutable(target)
        _require_mutable(scope)
        self._budget.checkpoint()
        previous = self._memory.read(target)
        proposed = Mutation(
            state=state,
            rule_id=rule_id,
            action=action,
            path=scope,
            previous_value=previous,
            new_value=MISSING,
            operation="delete",
        )
        decision = self._resolve_decision(proposed)
        if decision != MutationDecision.APPLY:
            self._handle_non_apply(proposed, decision, action_index=action_index)
            return decision
        self._budget.consume(BUDGET_MUTATIONS, 1)
        self._memory._delete(target)
        self._history.append(proposed)
        self._record_outcome(
            "mutation_applied",
            proposed,
            decision,
            action_index=action_index,
        )
        return decision
