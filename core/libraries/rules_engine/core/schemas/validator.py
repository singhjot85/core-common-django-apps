"""
Standalone Draft 2020-12 JSON Schema compiler and validator.

Compiles schemas once with local-only ``$ref`` handling (rejecting external
or remote references), enforces bounded schema size and depth, validates
instances without mutating them or materializing ``default`` annotations,
and reports structured JSON Pointer ``ValidationIssue`` diagnostics.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING

import jsonschema
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from core.libraries.rules_engine.core.exceptions import (
    RuleValidationError,
    SchemaValidationError,
)
from core.libraries.rules_engine.core.schemas.json_validation import (
    DEFAULT_JSON_LIMITS,
    JSONLimits,
    escape_json_pointer,
    join_json_pointer,
    validate_json_value,
)
from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass(frozen=True)
class SchemaLimits:
    """
    Structural limits enforced when compiling a JSON Schema document.

    Attributes:
        max_depth (int): Maximum nesting depth of the schema document.
        max_nodes (int): Maximum total JSON nodes in the schema document.
        max_string_length (int): Maximum length of any schema string value.
        max_collection_size (int): Maximum entries in any schema array or object.
    """

    max_depth: int = 32
    max_nodes: int = 5_000
    max_string_length: int = 16_384
    max_collection_size: int = 1_000


DEFAULT_SCHEMA_LIMITS = SchemaLimits()

_REF_KEYS = frozenset({"$ref", "$dynamicRef"})


def _check_local_refs(node: object, path: str = "") -> None:
    """
    Reject any ``$ref`` or ``$dynamicRef`` that does not stay local (``#`` prefix).
    """
    if isinstance(node, list):
        for index, item in enumerate(node):
            _check_local_refs(item, join_json_pointer(path, index))
        return
    if not isinstance(node, dict):
        return
    for key, value in node.items():
        child_path = join_json_pointer(path, str(key))
        if key in _REF_KEYS and (
            not isinstance(value, str) or not value.startswith("#")
        ):
            issue = ValidationIssue(
                code="remote_ref_not_allowed",
                message="Only local fragment '$ref' values starting with '#' are allowed.",
                path=child_path,
            )
            raise SchemaValidationError(
                issue.message,
                code=issue.code,
                issues=(issue,),
            )
        _check_local_refs(value, child_path)


def _format_error_path(base_path: str, error_path: list[str | int]) -> str:
    """
    Convert a ``jsonschema`` error deque into an RFC 6901 JSON Pointer string.
    """
    parts: list[str] = []
    if base_path:
        parts.append(base_path.rstrip("/"))
    for segment in error_path:
        parts.append(escape_json_pointer(str(segment)))
    if not parts:
        return ""
    joined = "/".join(parts)
    return joined if joined.startswith("/") else f"/{joined}"


def _build_issue(error: jsonschema.ValidationError, base_path: str) -> ValidationIssue:
    """
    Convert one ``jsonschema.ValidationError`` into a safe ``ValidationIssue``.
    """
    pointer = _format_error_path(base_path, list(error.absolute_path))
    validator_name = str(error.validator)
    return ValidationIssue(
        code=f"schema_{validator_name}",
        message=f"Schema constraint '{validator_name}' failed.",
        path=pointer,
        details={"validator": validator_name},
    )


@dataclass(frozen=True)
class CompiledSchema:
    """
    Immutable compiled representation of a Draft 2020-12 JSON Schema.

    Attributes:
        schema (dict[str, JSONValue]): Defensive deep copy of the compiled schema.
        validator (Draft202012Validator): Reusable ``jsonschema`` validator instance.
    """

    schema: dict[str, JSONValue]
    validator: Draft202012Validator


class JSONSchemaValidator:
    """
    Compile and validate JSON values against Draft 2020-12 schemas.

    Validation is side-effect free: it never mutates input instances and
    never injects JSON Schema ``default`` values.
    """

    def __init__(
        self,
        *,
        schema_limits: SchemaLimits = DEFAULT_SCHEMA_LIMITS,
        json_limits: JSONLimits = DEFAULT_JSON_LIMITS,
    ) -> None:
        """
        Initialize the validator with compile-time and instance bounds.

        Args:
            schema_limits (SchemaLimits, optional): Bounds enforced during
                ``compile()``. Defaults to ``DEFAULT_SCHEMA_LIMITS``.
            json_limits (JSONLimits, optional): Bounds enforced on instances
                during ``validate()``. Defaults to ``DEFAULT_JSON_LIMITS``.
        """
        self._schema_limits = schema_limits
        self._json_limits = json_limits

    def compile(self, schema: Mapping[str, JSONValue]) -> CompiledSchema:
        """
        Validate and compile a Draft 2020-12 schema with local-only references.

        Args:
            schema (Mapping[str, JSONValue]): Schema document to validate and compile.

        Returns:
            CompiledSchema: Reusable compiled schema carrying a deep-copied dict.

        Raises:
            ExecutionLimitExceeded:
            - Schema exceeds configured ``schema_limits``.
            SchemaValidationError:
            - Schema is not a dictionary or fails JSON type/value validation.
            - Schema contains a remote/external ``$ref`` or ``$dynamicRef``.
            - Schema violates the Draft 2020-12 meta-schema.
        """
        if not isinstance(schema, dict):
            raise SchemaValidationError(
                "JSON Schema must be an object.",
                code="invalid_schema",
            )
        json_limits = JSONLimits(
            max_depth=self._schema_limits.max_depth,
            max_nodes=self._schema_limits.max_nodes,
            max_string_length=self._schema_limits.max_string_length,
            max_collection_size=self._schema_limits.max_collection_size,
        )
        validate_json_value(schema, limits=json_limits, error_cls=SchemaValidationError)
        _check_local_refs(schema)
        schema_copy: dict[str, JSONValue] = copy.deepcopy(schema)
        try:
            Draft202012Validator.check_schema(schema_copy)
        except SchemaError as exc:
            raise SchemaValidationError(
                "Invalid Draft 2020-12 JSON Schema.",
                code="invalid_schema",
            ) from exc
        validator = Draft202012Validator(schema_copy)
        return CompiledSchema(schema=schema_copy, validator=validator)

    def validate(
        self,
        compiled: CompiledSchema,
        value: JSONValue,
        *,
        path: str = "",
        error_cls: type[RuleValidationError] = SchemaValidationError,
    ) -> None:
        """
        Validate ``value`` against ``compiled`` without mutating ``value``.

        Checks JSON compatibility first, then reports all schema violations
        sorted by path as structured JSON Pointer ``ValidationIssue`` entries.
        Does not inject JSON Schema ``default`` values.

        Args:
            compiled (CompiledSchema): Compiled schema from ``compile()``.
            value (JSONValue): Instance to validate.
            path (str, optional): Base JSON Pointer prefix for diagnostics.
                Defaults to ``""``.
            error_cls (type[RuleValidationError], optional): Exception class to
                raise on failure (for example, ``InputValidationError``).
                Defaults to ``SchemaValidationError``.

        Raises:
            RuleValidationError:
            - Subclass specified by ``error_cls`` when ``value`` fails JSON
              compatibility or violates ``compiled``.
            ExecutionLimitExceeded:
            - ``value`` exceeds configured ``json_limits``.
        """
        validate_json_value(
            value,
            limits=self._json_limits,
            path=path,
            error_cls=error_cls,
        )
        errors = sorted(
            compiled.validator.iter_errors(value),
            key=lambda err: [str(item) for item in err.absolute_path],
        )
        if not errors:
            return
        issues = tuple(_build_issue(err, path) for err in errors)
        raise error_cls(
            f"Value failed schema validation with {len(issues)} issue(s).",
            code="schema_validation_failed",
            issues=issues,
        )
