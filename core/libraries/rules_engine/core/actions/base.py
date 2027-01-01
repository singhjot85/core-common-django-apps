"""
Action extension contract, compiled action plan, and shared validation helpers.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.conflicts.base import MISSING
from core.libraries.rules_engine.core.exceptions import (
    ActionExecutionError,
    ExecutionLimitExceeded,
    InvalidExpressionError,
    PathResolutionError,
    RuleValidationError,
)
from core.libraries.rules_engine.core.memory.paths import (
    MUTABLE_NAMESPACES,
    parse_path,
)
from core.libraries.rules_engine.core.schemas.json_validation import (
    DEFAULT_JSON_LIMITS,
    JSONLimits,
    join_json_pointer,
    validate_json_value,
)
from core.libraries.rules_engine.core.types import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from core.libraries.rules_engine.core.conflicts.base import _MissingType
    from core.libraries.rules_engine.core.context import ActionContext
    from core.libraries.rules_engine.core.expressions.compiler import (
        CompiledExpression,
    )
    from core.libraries.rules_engine.core.expressions.evaluator import ExpressionEngine
    from core.libraries.rules_engine.core.types import JSONValue, Path

_ACTIVE_JSON_LIMITS: ContextVar[JSONLimits] = ContextVar(
    "rules_engine_active_json_limits",
    default=DEFAULT_JSON_LIMITS,
)


def get_active_json_limits() -> JSONLimits:
    """
    Return the ``JSONLimits`` active for the current validation call stack.

    Returns:
        JSONLimits: Scoped validation limits, or ``DEFAULT_JSON_LIMITS`` outside
            a ``use_json_limits()`` block.
    """
    return _ACTIVE_JSON_LIMITS.get()


@contextmanager
def use_json_limits(limits: JSONLimits) -> Iterator[None]:
    """
    Temporarily bind ``limits`` for action validation helpers in this context.

    Thread- and coroutine-safe via ``contextvars.ContextVar``. Keeps custom
    ``BaseAction.validate()`` signatures unchanged while honoring host limits.

    Args:
        limits (JSONLimits): Active JSON bounds to enforce during validation.

    Yields:
        None: Control returns to the caller with ``limits`` active.
    """
    token = _ACTIVE_JSON_LIMITS.set(limits)
    try:
        yield
    finally:
        _ACTIVE_JSON_LIMITS.reset(token)


@dataclass(frozen=True)
class CompiledAction:
    """
    Immutable compiled action descriptor stored inside ``CompiledAtomicRule``.

    Attributes:
        action (str): Registered action identifier.
        target (Path | None): Normalized target path tuple, or None for actions
            without a target (such as ``raise``).
        value (JSONValue | _MissingType): Deep-copied literal operand or ``MISSING``.
        expression (CompiledExpression | None): Compiled operand expression.
        payload (Mapping[str, JSONValue]): Frozen extra configuration map.
    """

    action: str
    target: Path | None = None
    value: JSONValue | _MissingType = MISSING
    expression: CompiledExpression | None = None
    payload: Mapping[str, JSONValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """
        Deep-copy mutable value and freeze extra payload mapping.
        """
        if self.value is not MISSING:
            object.__setattr__(self, "value", copy.deepcopy(self.value))
        frozen_payload = MappingProxyType(copy.deepcopy(dict(self.payload)))
        object.__setattr__(self, "payload", frozen_payload)


class BaseAction(ABC):
    """
    Extension contract for rule actions registered in ``action_registry``.
    """

    @abstractmethod
    def validate(
        self,
        raw: Mapping[str, JSONValue],
        *,
        path: str,
        expressions: ExpressionEngine,
    ) -> list[ValidationIssue]:
        """
        Validate a raw action mapping and return RFC 6901 ``ValidationIssue`` items.

        Args:
            raw (Mapping[str, JSONValue]): Raw DSL action object.
            path (str): JSON Pointer path identifying this action.
            expressions (ExpressionEngine): Compiler used to validate expressions.

        Returns:
            list[ValidationIssue]: Validation errors found, or an empty list.
        """

    @abstractmethod
    def compile(
        self,
        raw: Mapping[str, JSONValue],
        *,
        expressions: ExpressionEngine,
    ) -> CompiledAction:
        """
        Compile a validated raw action mapping into an immutable ``CompiledAction``.

        Args:
            raw (Mapping[str, JSONValue]): Validated DSL action object.
            expressions (ExpressionEngine): Compiler used for expression operands.

        Returns:
            CompiledAction: Immutable compiled action instance.
        """

    @abstractmethod
    def execute(self, context: ActionContext, action: CompiledAction) -> None:
        """
        Execute ``action`` strictly through ``context``.

        Args:
            context (ActionContext): Restricted mutation facade.
            action (CompiledAction): Compiled action descriptor.
        """


def validate_allowed_keys(
    raw: Mapping[str, JSONValue],
    allowed: frozenset[str],
    *,
    path: str,
) -> list[ValidationIssue]:
    """
    Report any unexpected keys present in an action mapping.

    Args:
        raw (Mapping[str, JSONValue]): Action object to inspect.
        allowed (frozenset[str]): Permitted key names.
        path (str): JSON Pointer prefix for diagnostics.

    Returns:
        list[ValidationIssue]: One issue per unexpected key.
    """
    issues: list[ValidationIssue] = []
    for key in sorted(raw):
        if key not in allowed:
            issues.append(
                ValidationIssue(
                    code="unknown_action_field",
                    message=f"Unexpected field '{key}' in action.",
                    path=join_json_pointer(path, key),
                )
            )
    return issues


def validate_mutable_target(
    raw: Mapping[str, JSONValue],
    *,
    path: str,
    require_nested: bool = False,
) -> list[ValidationIssue]:
    """
    Validate that ``raw['target']`` is a valid mutable memory path.

    Args:
        raw (Mapping[str, JSONValue]): Action object containing ``target``.
        path (str): JSON Pointer prefix for diagnostics.
        require_nested (bool, optional): Reject namespace roots when True.
            Defaults to False.

    Returns:
        list[ValidationIssue]: Issues describing any missing, malformed, or
            immutable target path.
    """
    target_path = join_json_pointer(path, "target")
    target = raw.get("target")
    if not isinstance(target, str) or not target:
        return [
            ValidationIssue(
                code="invalid_action_target",
                message="Action 'target' must be a non-empty path string.",
                path=target_path,
            )
        ]
    try:
        parsed = parse_path(target)
    except PathResolutionError as exc:
        return [
            ValidationIssue(
                code=exc.code,
                message=exc.message,
                path=target_path,
            )
        ]
    if parsed[0] not in MUTABLE_NAMESPACES:
        return [
            ValidationIssue(
                code="immutable_namespace",
                message=f"Action target namespace '{parsed[0]}' is read-only.",
                path=target_path,
            )
        ]
    if require_nested and len(parsed) < 2:
        return [
            ValidationIssue(
                code="invalid_action_target",
                message="Action 'target' cannot reference a namespace root.",
                path=target_path,
            )
        ]
    return []


def _validate_expression_field(
    raw: Mapping[str, JSONValue],
    *,
    path: str,
    expressions: ExpressionEngine,
) -> list[ValidationIssue]:
    """
    Compile ``raw['expression']`` and return a structured issue on failure.
    """
    expr_path = join_json_pointer(path, "expression")
    source = raw["expression"]
    if not isinstance(source, str) or not source.strip():
        return [
            ValidationIssue(
                code="invalid_expression",
                message="Action 'expression' must be a non-empty string.",
                path=expr_path,
            )
        ]
    try:
        expressions.compile(source)
    except (InvalidExpressionError, ExecutionLimitExceeded) as exc:
        return [
            ValidationIssue(
                code=exc.code,
                message=exc.message,
                path=expr_path,
            )
        ]
    return []


def validate_value_or_expression(
    raw: Mapping[str, JSONValue],
    *,
    path: str,
    expressions: ExpressionEngine,
    json_limits: JSONLimits | None = None,
) -> list[ValidationIssue]:
    """
    Require exactly one of ``value`` or ``expression`` and validate it.

    Args:
        raw (Mapping[str, JSONValue]): Action object to inspect.
        path (str): JSON Pointer prefix for diagnostics.
        expressions (ExpressionEngine): Expression compiler for syntax checks.
        json_limits (JSONLimits | None, optional): Explicit JSON bounds; when
            omitted, uses ``get_active_json_limits()``. Defaults to None.

    Returns:
        list[ValidationIssue]: Issues for missing, conflicting, or invalid operands.
    """
    has_value = "value" in raw
    has_expr = "expression" in raw
    if has_value and has_expr:
        return [
            ValidationIssue(
                code="conflicting_action_operands",
                message="Action must specify either 'value' or 'expression', not both.",
                path=path,
            )
        ]
    if not has_value and not has_expr:
        return [
            ValidationIssue(
                code="missing_action_operand",
                message="Action must specify either 'value' or 'expression'.",
                path=path,
            )
        ]
    if has_expr:
        return _validate_expression_field(raw, path=path, expressions=expressions)
    value_path = join_json_pointer(path, "value")
    limits = get_active_json_limits() if json_limits is None else json_limits
    try:
        validate_json_value(raw["value"], limits=limits, path=value_path)
    except (RuleValidationError, ExecutionLimitExceeded) as exc:
        return [
            ValidationIssue(
                code=exc.code,
                message=exc.message,
                path=value_path,
            )
        ]
    return []


def compile_value_or_expression(
    raw: Mapping[str, JSONValue],
    *,
    expressions: ExpressionEngine,
) -> tuple[JSONValue | _MissingType, CompiledExpression | None]:
    """
    Compile either the literal ``value`` or string ``expression`` operand.

    Args:
        raw (Mapping[str, JSONValue]): Validated action mapping.
        expressions (ExpressionEngine): Compiler for string expressions.

    Returns:
        tuple[JSONValue | _MissingType, CompiledExpression | None]: Pair of
            ``(value_or_missing, compiled_expression_or_none)``.
    """
    if "expression" in raw:
        return MISSING, expressions.compile(str(raw["expression"]))
    return copy.deepcopy(raw["value"]), None


def resolve_action_value(context: ActionContext, action: CompiledAction) -> JSONValue:
    """
    Evaluate an action's expression operand or return a copy of its literal value.

    Args:
        context (ActionContext): Action execution facade.
        action (CompiledAction): Compiled action descriptor.

    Returns:
        JSONValue: Isolated operand value ready for mutation.

    Raises:
        ActionExecutionError: Action contains neither ``value`` nor ``expression``.
    """
    if action.expression is not None:
        return context.evaluate(action.expression)
    if action.value is not MISSING:
        return copy.deepcopy(action.value)  # type: ignore[return-value]  # checked against MISSING
    raise ActionExecutionError(
        "Action is missing both 'value' and 'expression'.",
        code="missing_action_value",
    )
