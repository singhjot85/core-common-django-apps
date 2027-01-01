"""
Built-in inference strategies (``sequential`` and ``first_match``) and registry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.inference.base import (
    BaseInferenceStrategy,
    evaluate_and_execute_rule,
)
from core.libraries.rules_engine.core.registries.registry import (
    ComponentMetadata,
    Registry,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.compiler import CompiledState
    from core.libraries.rules_engine.core.context import ExecutionContext
    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue

DEFAULT_INFERENCE_STRATEGY = "sequential"


class SequentialStrategy(BaseInferenceStrategy):
    """
    Evaluate every rule in priority-descending order and execute all matches.
    """

    def validate(
        self,
        state_name: str,
        state_def: Mapping[str, JSONValue],
        *,
        path: str,
    ) -> list[ValidationIssue]:
        """
        Return no issues; ``sequential`` accepts standard state fields only.

        Args:
            state_name (str): Name of the state being validated.
            state_def (Mapping[str, JSONValue]): Raw DSL state dictionary.
            path (str): RFC 6901 JSON Pointer identifying the state.

        Returns:
            list[ValidationIssue]: Always empty.
        """
        return []

    def execute(self, state: CompiledState, context: ExecutionContext) -> None:
        """
        Evaluate and run all matching rules in ``state.rules`` order.

        Args:
            state (CompiledState): Compiled state with pre-sorted rules.
            context (ExecutionContext): Active invocation runtime context.
        """
        for rule in state.rules:
            evaluate_and_execute_rule(rule, state.name, context)


class FirstMatchStrategy(BaseInferenceStrategy):
    """
    Evaluate rules in priority-descending order and stop after the first match.
    """

    def validate(
        self,
        state_name: str,
        state_def: Mapping[str, JSONValue],
        *,
        path: str,
    ) -> list[ValidationIssue]:
        """
        Return no issues; ``first_match`` accepts standard state fields only.

        Args:
            state_name (str): Name of the state being validated.
            state_def (Mapping[str, JSONValue]): Raw DSL state dictionary.
            path (str): RFC 6901 JSON Pointer identifying the state.

        Returns:
            list[ValidationIssue]: Always empty.
        """
        return []

    def execute(self, state: CompiledState, context: ExecutionContext) -> None:
        """
        Execute rules in ``state.rules`` order and return after the first match.

        Args:
            state (CompiledState): Compiled state with pre-sorted rules.
            context (ExecutionContext): Active invocation runtime context.
        """
        for rule in state.rules:
            if evaluate_and_execute_rule(rule, state.name, context):
                return


def build_default_inference_registry(
    *,
    freeze: bool = True,
) -> Registry[BaseInferenceStrategy]:
    """
    Create an inference strategy registry populated with built-in v1 strategies.

    Args:
        freeze (bool, optional): Freeze the registry before returning it.
            Defaults to True.

    Returns:
        Registry[BaseInferenceStrategy]: Populated inference registry.
    """
    registry: Registry[BaseInferenceStrategy] = Registry(kind="inference_strategy")
    entries: list[tuple[str, BaseInferenceStrategy, str, str]] = [
        (
            "sequential",
            SequentialStrategy(),
            "Sequential",
            "Evaluate every rule in priority order and execute all matches.",
        ),
        (
            "first_match",
            FirstMatchStrategy(),
            "First Match",
            "Evaluate rules in priority order and stop after the first match.",
        ),
    ]
    for strategy_id, impl, label, description in entries:
        registry.register(
            strategy_id,
            impl,
            metadata=ComponentMetadata(
                kind="inference_strategy",
                id=strategy_id,
                label=label,
                description=description,
                parameter_schema={"type": "object"},
                capabilities={"builtin": True},
            ),
        )
    if freeze:
        registry.freeze()
    return registry
