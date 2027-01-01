"""
Shared exception hierarchy for the rules engine.

All public exceptions derive from ``RuleEngineError`` and carry a stable
``code``, safe public ``message``, optional structured ``issues``, and
optional non-sensitive ``details``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue


class RuleEngineError(Exception):
    """
    Base exception for all rules engine resolution, validation, and runtime errors.

    Attributes:
        default_code (str): Fallback error code used when ``code`` is omitted.
        message (str): Safe, human-readable error message.
        code (str): Stable machine-readable error code.
        issues (tuple[ValidationIssue, ...]): Structured diagnostics attached
            to this error.
        details (dict[str, JSONValue] | None): Shallow copy of optional
            non-sensitive context data.
    """

    default_code: str = "rule_engine_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        issues: Sequence[ValidationIssue] = (),
        details: Mapping[str, JSONValue] | None = None,
    ) -> None:
        """
        Initialize the error with a safe message and optional diagnostics.

        Args:
            message (str): Safe public error message. Do not embed secrets.
            code (str | None, optional): Override error code. Defaults to
                ``self.default_code``.
            issues (Sequence[ValidationIssue], optional): Structured validation
                issues associated with the failure. Defaults to ().
            details (Mapping[str, JSONValue] | None, optional): Extra
                non-sensitive metadata. Defaults to None.
        """
        super().__init__(message)
        self.message = message
        self.code = code if code is not None else self.default_code
        self.issues: tuple[ValidationIssue, ...] = tuple(issues)
        self.details: dict[str, JSONValue] | None = (
            dict(details) if details is not None else None
        )


class RuleResolutionError(RuleEngineError):
    """
    Base error raised when a requested rule or rule version cannot be resolved.
    """

    default_code = "rule_resolution_error"


class RuleNotFoundError(RuleResolutionError):
    """
    Raised when no rule matches the requested name within the current scope.
    """

    default_code = "rule_not_found"


class RuleVersionNotFoundError(RuleResolutionError):
    """
    Raised when no rule version matches the requested identifier or number.
    """

    default_code = "rule_version_not_found"


class RuleValidationError(RuleEngineError):
    """
    Base error raised for invalid definitions, expressions, schemas, or payloads.
    """

    default_code = "rule_validation_error"


class InvalidDefinitionError(RuleValidationError):
    """
    Raised when a rule definition violates structural or semantic rules.
    """

    default_code = "invalid_definition"


class InvalidExpressionError(RuleValidationError):
    """
    Raised when an expression fails syntax, allowlist, or compile-time checks.
    """

    default_code = "invalid_expression"


class SchemaValidationError(RuleValidationError):
    """
    Raised when a JSON Schema itself is invalid or a value violates a schema.
    """

    default_code = "schema_validation_error"


class InputValidationError(RuleValidationError):
    """
    Raised when invocation input fails JSON compatibility or input schema checks.
    """

    default_code = "input_validation_error"


class OutputValidationError(RuleValidationError):
    """
    Raised when rule output fails JSON compatibility or output schema checks.
    """

    default_code = "output_validation_error"


class RuleExecutionError(RuleEngineError):
    """
    Base error raised during expression evaluation, path access, or workflow execution.
    """

    default_code = "rule_execution_error"


class ExpressionEvaluationError(RuleExecutionError):
    """
    Raised when a compiled expression fails at runtime due to types or arithmetic.
    """

    default_code = "expression_evaluation_error"


class PathResolutionError(RuleExecutionError):
    """
    Raised when a path string is malformed or traverses an invalid container type.
    """

    default_code = "path_resolution_error"


class PathNotFoundError(PathResolutionError):
    """
    Raised when a valid path references a missing key or out-of-range index.
    """

    default_code = "path_not_found"


class ImmutableNamespaceError(RuleExecutionError):
    """
    Raised when code attempts to write or delete inside a read-only namespace.
    """

    default_code = "immutable_namespace"


class MutationConflictError(RuleExecutionError):
    """
    Raised when concurrent or conflicting mutations violate the active policy.
    """

    default_code = "mutation_conflict"


class ActionExecutionError(RuleExecutionError):
    """
    Raised when an action fails validation or execution.
    """

    default_code = "action_execution_error"


class TransitionResolutionError(RuleExecutionError):
    """
    Raised when state transitions cannot determine a valid next state.
    """

    default_code = "transition_resolution_error"


class ExecutionLimitExceeded(RuleExecutionError):
    """
    Raised when compilation, JSON validation, or execution exceeds a safety limit.
    """

    default_code = "execution_limit_exceeded"
