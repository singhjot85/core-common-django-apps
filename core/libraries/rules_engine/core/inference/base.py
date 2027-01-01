"""
Inference strategy extension contract and shared atomic-rule execution helper.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.budget import (
    BUDGET_ACTIONS_EXECUTED,
    BUDGET_RULES_EVALUATED,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.compiler import (
        CompiledAtomicRule,
        CompiledState,
    )
    from core.libraries.rules_engine.core.context import ExecutionContext
    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue


class BaseInferenceStrategy(ABC):
    """
    Extension contract controlling how rules inside a state are evaluated.
    """

    @abstractmethod
    def validate(
        self,
        state_name: str,
        state_def: Mapping[str, JSONValue],
        *,
        path: str,
    ) -> list[ValidationIssue]:
        """
        Validate strategy-specific fields on a state definition.

        Args:
            state_name (str): Name of the state being validated.
            state_def (Mapping[str, JSONValue]): Raw DSL state dictionary.
            path (str): RFC 6901 pointer identifying the state.

        Returns:
            list[ValidationIssue]: Strategy-specific validation issues.
        """

    @abstractmethod
    def execute(self, state: CompiledState, context: ExecutionContext) -> None:
        """
        Evaluate and run matching atomic rules for ``state``.

        Args:
            state (CompiledState): Immutable compiled state definition.
            context (ExecutionContext): Active invocation runtime context.
        """


def evaluate_and_execute_rule(
    rule: CompiledAtomicRule,
    state_name: str,
    context: ExecutionContext,
) -> bool:
    """
    Evaluate one atomic rule's condition and run its actions when matched.

    Side effects:
    - Charges ``rules_evaluated`` and (on match) ``actions_executed`` budgets.
    - Emits ``rule_evaluated`` and ``action_executed`` trace events.
    - Executes actions through ``ActionContext`` (mutating memory via policy).

    Args:
        rule (CompiledAtomicRule): Compiled atomic rule to evaluate.
        state_name (str): State owning the rule.
        context (ExecutionContext): Active invocation runtime context.

    Returns:
        bool: True when the rule matched and all its actions executed.

    Raises:
        ExecutionLimitExceeded: Time, rule, action, or mutation cap reached.
        RuleEngineError: Any expression, action, or conflict failure.
    """
    context.budget.checkpoint()
    context.budget.consume(BUDGET_RULES_EVALUATED, 1)
    matched = (
        True
        if rule.when is None
        else context.evaluate_condition(rule.when, rule_id=rule.id)
    )
    context.trace.record(
        "rule_evaluated",
        state=state_name,
        rule_id=rule.id,
        data={"matched": matched, "priority": rule.priority},
    )
    if not matched:
        return False
    for action_index, compiled_action in enumerate(rule.then):
        context.budget.checkpoint()
        context.budget.consume(BUDGET_ACTIONS_EXECUTED, 1)
        impl = context.action_registry.resolve(compiled_action.action)
        action_ctx = context.action_context(
            state=state_name,
            rule_id=rule.id,
            action_name=compiled_action.action,
            action_index=action_index,
        )
        impl.execute(action_ctx, compiled_action)
        context.trace.record(
            "action_executed",
            state=state_name,
            rule_id=rule.id,
            data={"action": compiled_action.action, "action_index": action_index},
        )
    return True
