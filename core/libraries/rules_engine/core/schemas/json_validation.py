"""
Strict JSON compatibility and structural bounds validation.

Rejects non-JSON Python objects, non-string dictionary keys, non-finite
floats, oversized integers, excessive nesting, and oversized containers
before values are copied or evaluated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    RuleValidationError,
    SchemaValidationError,
)
from core.libraries.rules_engine.core.types import JSONValue, ValidationIssue


@dataclass(frozen=True)
class JSONLimits:
    """
    Structural limits enforced when validating JSON-compatible values.

    Attributes:
        max_depth (int): Maximum container nesting depth. Defaults to 32.
        max_nodes (int): Maximum total visited JSON nodes. Defaults to 10_000.
        max_string_length (int): Maximum length for any string key or value.
            Defaults to 65_536.
        max_collection_size (int): Maximum entries in any single list or dict.
            Defaults to 1_000.
        max_int_bits (int): Maximum bit length for integers. Defaults to 256.
    """

    max_depth: int = 32
    max_nodes: int = 10_000
    max_string_length: int = 65_536
    max_collection_size: int = 1_000
    max_int_bits: int = 256


DEFAULT_JSON_LIMITS = JSONLimits()


def is_finite_number(value: object) -> bool:
    """
    Return True for finite ``int`` or ``float`` values, excluding ``bool``.

    Python treats ``bool`` as a subclass of ``int``; this helper prevents
    booleans and ``NaN``/``Infinity`` from passing numeric checks.

    Args:
        value (object): Candidate numeric value.

    Returns:
        bool: True if ``value`` is an ``int`` (not ``bool``) or finite ``float``.
    """
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def escape_json_pointer(token: str) -> str:
    """
    Escape a single key token per RFC 6901 JSON Pointer rules.

    Replaces ``~`` before ``/`` so encoded slashes are not double-escaped.

    Args:
        token (str): Raw object key or path segment string.

    Returns:
        str: Escaped JSON Pointer segment.
    """
    return token.replace("~", "~0").replace("/", "~1")


def join_json_pointer(base: str, token: str | int) -> str:
    """
    Append a dictionary key or list index to a JSON Pointer path.

    Args:
        base (str): Existing JSON Pointer prefix (empty string for root).
        token (str | int): Dictionary key or list index to append.

    Returns:
        str: Combined RFC 6901 JSON Pointer path.
    """
    segment = escape_json_pointer(str(token))
    return f"{base}/{segment}" if base else f"/{segment}"


class _JSONChecker:
    """
    Stateful recursive validator tracking node count against ``JSONLimits``.
    """

    def __init__(
        self,
        limits: JSONLimits,
        error_cls: type[RuleValidationError],
    ) -> None:
        """
        Initialize the checker with limits and the exception class to raise.
        """
        self._limits = limits
        self._error_cls = error_cls
        self._nodes = 0

    def _fail(self, code: str, message: str, path: str) -> None:
        """
        Raise the configured validation error with one structured issue.
        """
        issue = ValidationIssue(code=code, message=message, path=path)
        raise self._error_cls(message, code=code, issues=(issue,))

    def _limit_fail(self, code: str, message: str, path: str) -> None:
        """
        Raise ``ExecutionLimitExceeded`` with one structured issue.
        """
        issue = ValidationIssue(code=code, message=message, path=path)
        raise ExecutionLimitExceeded(message, code=code, issues=(issue,))

    def _bump_node(self, path: str) -> None:
        """
        Increment visited node count and enforce ``max_nodes``.
        """
        self._nodes += 1
        if self._nodes > self._limits.max_nodes:
            self._limit_fail(
                "json_max_nodes_exceeded",
                f"JSON value exceeds max node count of {self._limits.max_nodes}.",
                path,
            )

    def check(self, value: object, path: str, depth: int) -> None:
        """
        Recursively validate a value's type, finiteness, and structural bounds.
        """
        self._bump_node(path)
        if depth > self._limits.max_depth:
            self._limit_fail(
                "json_max_depth_exceeded",
                f"JSON value exceeds max depth of {self._limits.max_depth}.",
                path,
            )
        if value is None or isinstance(value, bool):
            return
        if isinstance(value, int):
            self._check_int(value, path)
            return
        if isinstance(value, float):
            self._check_float(value, path)
            return
        if isinstance(value, str):
            self._check_str(value, path)
            return
        if isinstance(value, list):
            self._check_list(value, path, depth)
            return
        if isinstance(value, dict):
            self._check_dict(value, path, depth)
            return
        self._fail(
            "invalid_json_type",
            f"Unsupported non-JSON value of type '{type(value).__name__}'.",
            path,
        )

    def _check_int(self, value: int, path: str) -> None:
        """
        Ensure integer bit length stays within ``max_int_bits``.
        """
        if value.bit_length() > self._limits.max_int_bits:
            self._limit_fail(
                "json_int_too_large",
                f"Integer exceeds max bit length of {self._limits.max_int_bits}.",
                path,
            )

    def _check_float(self, value: float, path: str) -> None:
        """
        Reject ``NaN``, ``Infinity``, and ``-Infinity``.
        """
        if not math.isfinite(value):
            self._fail(
                "non_finite_number",
                "Float values must be finite.",
                path,
            )

    def _check_str(self, value: str, path: str) -> None:
        """
        Ensure string length stays within ``max_string_length``.
        """
        if len(value) > self._limits.max_string_length:
            self._limit_fail(
                "json_string_too_long",
                f"String exceeds max length of {self._limits.max_string_length}.",
                path,
            )

    def _check_list(self, value: list[object], path: str, depth: int) -> None:
        """
        Ensure list length is bounded and validate every element.
        """
        if len(value) > self._limits.max_collection_size:
            self._limit_fail(
                "json_collection_too_large",
                f"Array exceeds max size of {self._limits.max_collection_size}.",
                path,
            )
        for index, item in enumerate(value):
            self.check(item, join_json_pointer(path, index), depth + 1)

    def _check_dict(self, value: dict[object, object], path: str, depth: int) -> None:
        """
        Ensure dict keys are strings, size is bounded, and values are valid JSON.
        """
        if len(value) > self._limits.max_collection_size:
            self._limit_fail(
                "json_collection_too_large",
                f"Object exceeds max size of {self._limits.max_collection_size}.",
                path,
            )
        for key, item in value.items():
            if not isinstance(key, str):
                self._fail(
                    "invalid_json_key",
                    "Object keys must be strings.",
                    path,
                )
            self._check_str(key, path)
            self.check(item, join_json_pointer(path, key), depth + 1)


def validate_json_value(
    value: object,
    *,
    limits: JSONLimits = DEFAULT_JSON_LIMITS,
    path: str = "",
    error_cls: type[RuleValidationError] = SchemaValidationError,
) -> JSONValue:
    """
    Validate that ``value`` is strictly JSON-compatible and within ``limits``.

    Rejects non-JSON Python types, non-string dict keys, and non-finite floats
    before values are copied or evaluated. Error details omit raw values.

    Args:
        value (object): Value to inspect recursively.
        limits (JSONLimits, optional): Structural bounds to enforce. Defaults
            to ``DEFAULT_JSON_LIMITS``.
        path (str, optional): Base JSON Pointer path for diagnostics. Defaults
            to ``""``.
        error_cls (type[RuleValidationError], optional): Exception class raised
            for type, key, or finiteness violations. Defaults to
            ``SchemaValidationError``.

    Returns:
        JSONValue: The validated ``value`` unchanged.

    Raises:
        RuleValidationError:
        - Subclass specified by ``error_cls`` on unsupported Python types,
          non-string object keys, or non-finite floats.
        ExecutionLimitExceeded:
        - Depth, node count, string length, integer bit length, or collection
          size exceeds ``limits``.
    """
    checker = _JSONChecker(limits=limits, error_cls=error_cls)
    checker.check(value, path, depth=0)
    return value  # type: ignore[return-value]  # validated recursively above
