"""
Public ``RuleEngine`` facade wiring registries, validation, compiler, and executor.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.actions.builtins import (
    build_default_action_registry,
)
from core.libraries.rules_engine.core.budget import (
    DEFAULT_EXECUTION_LIMITS,
    ExecutionLimits,
)
from core.libraries.rules_engine.core.compiler import CompiledRule, RuleCompiler
from core.libraries.rules_engine.core.conflicts.policies import (
    build_default_conflict_policy_registry,
)
from core.libraries.rules_engine.core.executor import ExecutionResult, WorkflowExecutor
from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
from core.libraries.rules_engine.core.expressions.limits import (
    DEFAULT_EXPRESSION_LIMITS,
    ExpressionLimits,
)
from core.libraries.rules_engine.core.inference.strategies import (
    build_default_inference_registry,
)
from core.libraries.rules_engine.core.registries.functions import (
    FunctionSpec,
    build_default_function_registry,
)
from core.libraries.rules_engine.core.schemas.validator import (
    DEFAULT_SCHEMA_LIMITS,
    JSONSchemaValidator,
    SchemaLimits,
)
from core.libraries.rules_engine.core.tracing.collector import TraceLevel
from core.libraries.rules_engine.core.transitions.policies import (
    build_default_transition_registry,
)
from core.libraries.rules_engine.core.validation.dsl import validate_definition

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from core.libraries.rules_engine.core.actions.base import BaseAction
    from core.libraries.rules_engine.core.budget import ExecutionLimitsOverride
    from core.libraries.rules_engine.core.conflicts.base import BaseConflictPolicy
    from core.libraries.rules_engine.core.inference.base import BaseInferenceStrategy
    from core.libraries.rules_engine.core.registries.registry import Registry
    from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy
    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue


class RuleEngine:
    """
    Pure-Python facade for validating, compiling, and executing declarative rules.

    Default registries are freshly created and frozen. Compiled plans carry no
    mutable invocation state and may be executed concurrently across threads.
    """

    def __init__(
        self,
        *,
        action_registry: Registry[BaseAction] | None = None,
        inference_registry: Registry[BaseInferenceStrategy] | None = None,
        transition_registry: Registry[BaseTransitionPolicy] | None = None,
        conflict_registry: Registry[BaseConflictPolicy] | None = None,
        function_registry: Registry[FunctionSpec] | None = None,
        expression_limits: ExpressionLimits = DEFAULT_EXPRESSION_LIMITS,
        schema_limits: SchemaLimits = DEFAULT_SCHEMA_LIMITS,
        hard_limits: ExecutionLimits = DEFAULT_EXECUTION_LIMITS,
    ) -> None:
        """
        Configure registries and hard bounds for compilation and execution.

        Args:
            action_registry (Registry[BaseAction] | None, optional): Custom
                action registry. Defaults to a fresh frozen default registry.
            inference_registry (Registry[BaseInferenceStrategy] | None, optional):
                Custom inference registry. Defaults to default frozen registry.
            transition_registry (Registry[BaseTransitionPolicy] | None, optional):
                Custom transition registry. Defaults to default frozen registry.
            conflict_registry (Registry[BaseConflictPolicy] | None, optional):
                Custom conflict policy registry. Defaults to default frozen registry.
            function_registry (Registry[FunctionSpec] | None, optional): Custom
                expression function registry. Defaults to default frozen registry.
            expression_limits (ExpressionLimits, optional): AST/expression bounds.
                Defaults to ``DEFAULT_EXPRESSION_LIMITS``.
            schema_limits (SchemaLimits, optional): Schema compilation bounds.
                Defaults to ``DEFAULT_SCHEMA_LIMITS``.
            hard_limits (ExecutionLimits, optional): Hard execution caps that
                rule or caller overrides may only tighten. Defaults to
                ``DEFAULT_EXECUTION_LIMITS``.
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
        self._functions = (
            build_default_function_registry(freeze=True)
            if function_registry is None
            else function_registry
        )
        self._hard_limits = hard_limits
        self._expressions = ExpressionEngine(
            function_registry=self._functions,
            limits=expression_limits,
        )
        self._schema_validator = JSONSchemaValidator(
            schema_limits=schema_limits,
            json_limits=hard_limits.to_json_limits(),
        )
        self._compiler = RuleCompiler(
            action_registry=self._actions,
            inference_registry=self._inference,
            transition_registry=self._transitions,
            conflict_registry=self._conflicts,
            expression_engine=self._expressions,
            schema_validator=self._schema_validator,
            hard_limits=hard_limits,
        )
        self._executor = WorkflowExecutor(
            action_registry=self._actions,
            inference_registry=self._inference,
            transition_registry=self._transitions,
            conflict_registry=self._conflicts,
            expression_engine=self._expressions,
            schema_limits=schema_limits,
        )

    @property
    def action_registry(self) -> Registry[BaseAction]:
        """
        Return the configured action registry.
        """
        return self._actions

    @property
    def inference_registry(self) -> Registry[BaseInferenceStrategy]:
        """
        Return the configured inference strategy registry.
        """
        return self._inference

    @property
    def transition_registry(self) -> Registry[BaseTransitionPolicy]:
        """
        Return the configured transition policy registry.
        """
        return self._transitions

    @property
    def conflict_registry(self) -> Registry[BaseConflictPolicy]:
        """
        Return the configured conflict policy registry.
        """
        return self._conflicts

    @property
    def function_registry(self) -> Registry[FunctionSpec]:
        """
        Return the configured expression function registry.
        """
        return self._functions

    @property
    def hard_limits(self) -> ExecutionLimits:
        """
        Return the configured hard ``ExecutionLimits``.
        """
        return self._hard_limits

    def validate_definition(
        self,
        *,
        rule: Mapping[str, JSONValue],
        config: Mapping[str, JSONValue],
        input_schema: Mapping[str, JSONValue],
        output_schema: Mapping[str, JSONValue],
    ) -> list[ValidationIssue]:
        """
        Validate a rule definition, config, and schemas using this engine's registries.

        Args:
            rule (Mapping[str, JSONValue]): Rule DSL dictionary.
            config (Mapping[str, JSONValue]): Static read-only configuration.
            input_schema (Mapping[str, JSONValue]): Draft 2020-12 input schema.
            output_schema (Mapping[str, JSONValue]): Draft 2020-12 output schema.

        Returns:
            list[ValidationIssue]: Collected RFC 6901 diagnostics (empty if valid).
        """
        return validate_definition(
            rule=rule,
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
            action_registry=self._actions,
            inference_registry=self._inference,
            transition_registry=self._transitions,
            conflict_registry=self._conflicts,
            expression_engine=self._expressions,
            schema_validator=self._schema_validator,
            hard_limits=self._hard_limits,
        )

    def compile(
        self,
        *,
        rule: Mapping[str, JSONValue],
        config: Mapping[str, JSONValue],
        input_schema: Mapping[str, JSONValue],
        output_schema: Mapping[str, JSONValue],
    ) -> CompiledRule:
        """
        Validate and compile a rule definition into an immutable ``CompiledRule``.

        Args:
            rule (Mapping[str, JSONValue]): Rule DSL dictionary.
            config (Mapping[str, JSONValue]): Static read-only configuration.
            input_schema (Mapping[str, JSONValue]): Draft 2020-12 input schema.
            output_schema (Mapping[str, JSONValue]): Draft 2020-12 output schema.

        Returns:
            CompiledRule: Frozen, concurrency-safe compiled workflow plan.

        Raises:
            InvalidDefinitionError: Validation produced one or more issues.
        """
        return self._compiler.compile(
            rule=rule,
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
        )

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
        Execute a pre-compiled workflow plan against ``payload``.

        Args:
            compiled (CompiledRule): Immutable plan produced by ``compile()``.
            payload (Mapping[str, JSONValue]): Invocation input JSON object.
            limits (ExecutionLimitsOverride | Mapping[str, JSONValue] | None, optional):
                Tightening-only per-run limit overrides. Defaults to None.
            trace_level (TraceLevel, optional): Trace verbosity. Defaults to
                ``TraceLevel.OFF``.
            trace_redactor (Callable | None, optional): Optional redaction hook
                for trace payloads. Defaults to None.

        Returns:
            ExecutionResult: Validated output, final state, counters, and trace.

        Raises:
            InvalidDefinitionError: Override attempts to loosen a hard cap.
            RuleEngineError: Runtime validation, execution, conflict, transition,
                or budget failure with bounded trace attached in ``exc.details``.
        """
        return self._executor.run(
            compiled,
            payload,
            limits=limits,
            trace_level=trace_level,
            trace_redactor=trace_redactor,
        )

    def execute(
        self,
        *,
        rule: Mapping[str, JSONValue],
        config: Mapping[str, JSONValue],
        input_schema: Mapping[str, JSONValue],
        output_schema: Mapping[str, JSONValue],
        payload: Mapping[str, JSONValue],
        limits: ExecutionLimitsOverride | Mapping[str, JSONValue] | None = None,
        trace_level: TraceLevel = TraceLevel.OFF,
        trace_redactor: Callable[[dict[str, JSONValue]], dict[str, JSONValue]]
        | None = None,
    ) -> ExecutionResult:
        """
        Compile a rule definition and immediately execute it against ``payload``.

        Args:
            rule (Mapping[str, JSONValue]): Rule DSL dictionary.
            config (Mapping[str, JSONValue]): Static read-only configuration.
            input_schema (Mapping[str, JSONValue]): Draft 2020-12 input schema.
            output_schema (Mapping[str, JSONValue]): Draft 2020-12 output schema.
            payload (Mapping[str, JSONValue]): Invocation input JSON object.
            limits (ExecutionLimitsOverride | Mapping[str, JSONValue] | None, optional):
                Tightening-only per-run limit overrides. Defaults to None.
            trace_level (TraceLevel, optional): Trace verbosity. Defaults to
                ``TraceLevel.OFF``.
            trace_redactor (Callable | None, optional): Optional redaction hook
                for trace payloads. Defaults to None.

        Returns:
            ExecutionResult: Validated output, final state, counters, and trace.

        Raises:
            InvalidDefinitionError: Definition invalid or override loosens a cap.
            RuleEngineError: Runtime failure with bounded trace in ``exc.details``.
        """
        compiled = self.compile(
            rule=rule,
            config=config,
            input_schema=input_schema,
            output_schema=output_schema,
        )
        return self.run(
            compiled,
            payload,
            limits=limits,
            trace_level=trace_level,
            trace_redactor=trace_redactor,
        )
