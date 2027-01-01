"""
Built-in ``ordered_first_match`` transition policy and default registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.budget import BUDGET_TRANSITIONS_EVALUATED
from core.libraries.rules_engine.core.exceptions import TransitionResolutionError
from core.libraries.rules_engine.core.registries.registry import (
    ComponentMetadata,
    Registry,
)
from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.compiler import CompiledState
    from core.libraries.rules_engine.core.context import ExecutionContext
    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue

DEFAULT_TRANSITION_POLICY = "ordered_first_match"


class OrderedFirstMatchPolicy(BaseTransitionPolicy):
    """
    Evaluate conditional transitions in order and fall back to ``next`` if set.
    """

    def validate(
        self,
        state_name: str,
        state_def: Mapping[str, JSONValue],
        *,
        path: str,
    ) -> list[ValidationIssue]:
        """
        Return no extra issues; structural checks run in DSL validation.

        Args:
            state_name (str): Name of the state being validated.
            state_def (Mapping[str, JSONValue]): Raw DSL state dictionary.
            path (str): RFC 6901 JSON Pointer identifying the state.

        Returns:
            list[ValidationIssue]: Always empty.
        """
        return []

    def destinations(self, state: CompiledState) -> tuple[str, ...]:
        """
        Return conditional transition targets plus fallback ``next_state``.

        Args:
            state (CompiledState): Compiled workflow state.

        Returns:
            tuple[str, ...]: Declared destination state names.
        """
        targets = [transition.next_state for transition in state.transitions]
        if state.next_state is not None:
            targets.append(state.next_state)
        return tuple(targets)

    def resolve(self, state: CompiledState, context: ExecutionContext) -> str:
        """
        Return the first matching transition target or fallback ``next_state``.

        Side effects:
        - Checks deadline and charges ``transitions_evaluated`` per check.
        - Emits ``transition_resolved`` trace events.

        Args:
            state (CompiledState): Current non-terminal compiled state.
            context (ExecutionContext): Active invocation runtime context.

        Returns:
            str: Name of the chosen destination state.

        Raises:
            TransitionResolutionError: No conditional transition matched and no
                fallback ``next_state`` is configured.
            ExecutionLimitExceeded: Time or transition evaluation cap reached.
        """
        for transition in state.transitions:
            context.budget.checkpoint()
            context.budget.consume(BUDGET_TRANSITIONS_EVALUATED, 1)
            if transition.when is None:
                context.trace.record(
                    "transition_evaluated",
                    state=state.name,
                    data={
                        "next": transition.next_state,
                        "matched": True,
                        "default": True,
                    },
                )
                return transition.next_state
            matched = context.evaluate_condition(transition.when)
            context.trace.record(
                "transition_evaluated",
                state=state.name,
                data={"next": transition.next_state, "matched": matched},
            )
            if matched:
                return transition.next_state
        if state.next_state is not None:
            context.budget.checkpoint()
            context.budget.consume(BUDGET_TRANSITIONS_EVALUATED, 1)
            context.trace.record(
                "transition_evaluated",
                state=state.name,
                data={"next": state.next_state, "matched": True, "default": True},
            )
            return state.next_state
        raise TransitionResolutionError(
            f"No transition matched from state '{state.name}'.",
            code="no_matching_transition",
            details={"state": state.name},
        )


def build_default_transition_registry(
    *,
    freeze: bool = True,
) -> Registry[BaseTransitionPolicy]:
    """
    Create a transition policy registry populated with built-in v1 policies.

    Args:
        freeze (bool, optional): Freeze the registry before returning it.
            Defaults to True.

    Returns:
        Registry[BaseTransitionPolicy]: Populated transition registry.
    """
    registry: Registry[BaseTransitionPolicy] = Registry(kind="transition_policy")
    registry.register(
        "ordered_first_match",
        OrderedFirstMatchPolicy(),
        metadata=ComponentMetadata(
            kind="transition_policy",
            id="ordered_first_match",
            label="Ordered First Match",
            description="Check conditional transitions in order and fall back to next.",
            parameter_schema={"type": "object"},
            capabilities={"builtin": True},
        ),
    )
    if freeze:
        registry.freeze()
    return registry
