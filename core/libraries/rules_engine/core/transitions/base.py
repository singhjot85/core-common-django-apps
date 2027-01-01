"""
Transition policy extension contract for workflow state routing.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.compiler import CompiledState
    from core.libraries.rules_engine.core.context import ExecutionContext
    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue


class BaseTransitionPolicy(ABC):
    """
    Extension contract determining the next state after a non-terminal state.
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
        Validate policy-specific transition fields on a raw state definition.

        Args:
            state_name (str): Name of the state being validated.
            state_def (Mapping[str, JSONValue]): Raw DSL state dictionary.
            path (str): RFC 6901 pointer identifying the state.

        Returns:
            list[ValidationIssue]: Policy-specific validation issues.
        """

    @abstractmethod
    def destinations(self, state: CompiledState) -> tuple[str, ...]:
        """
        Return every possible destination state reachable from ``state``.

        Args:
            state (CompiledState): Compiled workflow state.

        Returns:
            tuple[str, ...]: Candidate next state names.
        """

    @abstractmethod
    def resolve(self, state: CompiledState, context: ExecutionContext) -> str:
        """
        Choose the single next state name after ``state`` finishes inference.

        Args:
            state (CompiledState): Current non-terminal compiled state.
            context (ExecutionContext): Active invocation runtime context.

        Returns:
            str: Name of the next state to enter.

        Raises:
            TransitionResolutionError: No valid destination matched.
        """
