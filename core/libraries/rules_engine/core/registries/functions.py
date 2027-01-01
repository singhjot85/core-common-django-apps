"""
Built-in pure function registry for expression evaluation.

Provides validated wrappers for ``len``, ``sum``, ``min``, ``max``, ``abs``,
``between``, ``contains``, and ``coalesce``. Numeric helpers explicitly reject
``bool`` and non-finite floats.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import ExpressionEvaluationError
from core.libraries.rules_engine.core.registries.registry import (
    ComponentMetadata,
    Registry,
)
from core.libraries.rules_engine.core.schemas.json_validation import is_finite_number

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from core.libraries.rules_engine.core.types import JSONValue


def _require_number(value: JSONValue, name: str) -> int | float:
    """
    Validate that ``value`` is a finite non-bool number.
    """
    if not is_finite_number(value):
        raise ExpressionEvaluationError(
            f"Function argument '{name}' must be a finite number."
        )
    return value  # type: ignore[return-value]  # validated by is_finite_number


def _require_number_sequence(value: JSONValue, func_name: str) -> list[int | float]:
    """
    Validate that ``value`` is a list of finite non-bool numbers.
    """
    if not isinstance(value, list):
        raise ExpressionEvaluationError(
            f"Function '{func_name}' expects a list of numbers."
        )
    numbers: list[int | float] = []
    for item in value:
        numbers.append(_require_number(item, f"{func_name}[]"))
    return numbers


def _check_finite_result(value: int | float, func_name: str) -> int | float:
    """
    Reject non-finite float results from numeric built-ins.
    """
    if isinstance(value, float) and not math.isfinite(value):
        raise ExpressionEvaluationError(
            f"Function '{func_name}' produced a non-finite number."
        )
    return value


def _fn_len(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return the length of a list, string, or dictionary.
    """
    target = args[0]
    if not isinstance(target, (list, str, dict)):
        raise ExpressionEvaluationError(
            "Function 'len' expects a list, string, or object."
        )
    return len(target)


def _fn_sum(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return the sum of a list of finite numbers (0 for an empty list).
    """
    numbers = _require_number_sequence(args[0], "sum")
    total: int | float = sum(numbers)
    return _check_finite_result(total, "sum")


def _fn_min(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return the minimum value of a non-empty list of finite numbers.
    """
    numbers = _require_number_sequence(args[0], "min")
    if not numbers:
        raise ExpressionEvaluationError("Function 'min' requires a non-empty list.")
    return min(numbers)


def _fn_max(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return the maximum value of a non-empty list of finite numbers.
    """
    numbers = _require_number_sequence(args[0], "max")
    if not numbers:
        raise ExpressionEvaluationError("Function 'max' requires a non-empty list.")
    return max(numbers)


def _fn_abs(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return the absolute value of a finite number.
    """
    value = _require_number(args[0], "value")
    return _check_finite_result(abs(value), "abs")


def _fn_between(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return True when ``lower <= value <= upper`` for finite numbers.
    """
    value = _require_number(args[0], "value")
    lower = _require_number(args[1], "lower")
    upper = _require_number(args[2], "upper")
    return lower <= value <= upper


def _fn_contains(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return True when ``item`` is contained in a list, string, or object keys.
    """
    container, item = args[0], args[1]
    if isinstance(container, list):
        return item in container
    if isinstance(container, str):
        if not isinstance(item, str):
            raise ExpressionEvaluationError(
                "Function 'contains' on a string requires a string needle."
            )
        return item in container
    if isinstance(container, dict):
        if not isinstance(item, str):
            raise ExpressionEvaluationError(
                "Function 'contains' on an object requires a string key."
            )
        return item in container
    raise ExpressionEvaluationError(
        "Function 'contains' expects a list, string, or object."
    )


def _fn_coalesce(args: Sequence[JSONValue]) -> JSONValue:
    """
    Return the first argument that is not ``None``, or ``None`` if all are ``None``.
    """
    for arg in args:
        if arg is not None:
            return arg
    return None


@dataclass(frozen=True)
class FunctionSpec:
    """
    Descriptor binding a pure callable to its compile-time arity bounds.

    Attributes:
        func (Callable[[Sequence[JSONValue]], JSONValue]): Trusted pure callable.
        min_args (int): Minimum required positional argument count.
        max_args (int | None): Maximum positional argument count, or None
            when unbounded.
    """

    func: Callable[[Sequence[JSONValue]], JSONValue]
    min_args: int
    max_args: int | None

    def check_arity(self, name: str, count: int) -> None:
        """
        Validate that ``count`` positional arguments satisfy this function's arity.

        Args:
            name (str): Registered function name for error messages.
            count (int): Number of positional arguments supplied.

        Raises:
            ExpressionEvaluationError:
            - ``count`` is less than ``min_args``.
            - ``max_args`` is set and ``count`` exceeds ``max_args``.
        """
        if count < self.min_args:
            raise ExpressionEvaluationError(
                f"Function '{name}' expects at least {self.min_args} argument(s), got {count}."
            )
        if self.max_args is not None and count > self.max_args:
            raise ExpressionEvaluationError(
                f"Function '{name}' expects at most {self.max_args} argument(s), got {count}."
            )

    def invoke(self, name: str, args: Sequence[JSONValue]) -> JSONValue:
        """
        Validate arity and call the underlying pure function.

        Args:
            name (str): Registered function name for error messages.
            args (Sequence[JSONValue]): Positional arguments evaluated in order.

        Returns:
            JSONValue: Result returned by ``self.func``.

        Raises:
            ExpressionEvaluationError:
            - Argument count violates ``min_args``/``max_args``.
            - Underlying function rejects an argument type or value.
        """
        self.check_arity(name, len(args))
        return self.func(args)


def _builtin_entries() -> list[tuple[str, FunctionSpec, ComponentMetadata]]:
    """
    Return the built-in pure function specifications and metadata.
    """
    number_list_schema: dict[str, JSONValue] = {
        "type": "array",
        "minItems": 1,
        "maxItems": 1,
        "items": {"type": "array", "items": {"type": "number"}},
    }
    return [
        (
            "len",
            FunctionSpec(func=_fn_len, min_args=1, max_args=1),
            ComponentMetadata(
                kind="function",
                id="len",
                label="Length",
                description="Return the length of a list, string, or object",
                parameter_schema={"type": "array", "minItems": 1, "maxItems": 1},
                capabilities={"pure": True, "return_type": "integer"},
            ),
        ),
        (
            "sum",
            FunctionSpec(func=_fn_sum, min_args=1, max_args=1),
            ComponentMetadata(
                kind="function",
                id="sum",
                label="Sum",
                description="Sum all numbers in a list",
                parameter_schema=number_list_schema,
                capabilities={"pure": True, "return_type": "number"},
            ),
        ),
        (
            "min",
            FunctionSpec(func=_fn_min, min_args=1, max_args=1),
            ComponentMetadata(
                kind="function",
                id="min",
                label="Minimum",
                description="Return the smallest number in a non-empty list",
                parameter_schema=number_list_schema,
                capabilities={"pure": True, "return_type": "number"},
            ),
        ),
        (
            "max",
            FunctionSpec(func=_fn_max, min_args=1, max_args=1),
            ComponentMetadata(
                kind="function",
                id="max",
                label="Maximum",
                description="Return the largest number in a non-empty list",
                parameter_schema=number_list_schema,
                capabilities={"pure": True, "return_type": "number"},
            ),
        ),
        (
            "abs",
            FunctionSpec(func=_fn_abs, min_args=1, max_args=1),
            ComponentMetadata(
                kind="function",
                id="abs",
                label="Absolute value",
                description="Return the absolute value of a finite number",
                parameter_schema={
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 1,
                    "items": {"type": "number"},
                },
                capabilities={"pure": True, "return_type": "number"},
            ),
        ),
        (
            "between",
            FunctionSpec(func=_fn_between, min_args=3, max_args=3),
            ComponentMetadata(
                kind="function",
                id="between",
                label="Between (inclusive)",
                description="Check inclusive lower and upper bounds",
                parameter_schema={
                    "type": "array",
                    "minItems": 3,
                    "maxItems": 3,
                    "items": {"type": "number"},
                },
                capabilities={"pure": True, "return_type": "boolean"},
            ),
        ),
        (
            "contains",
            FunctionSpec(func=_fn_contains, min_args=2, max_args=2),
            ComponentMetadata(
                kind="function",
                id="contains",
                label="Contains",
                description="Check membership in a list, string, or object",
                parameter_schema={"type": "array", "minItems": 2, "maxItems": 2},
                capabilities={"pure": True, "return_type": "boolean"},
            ),
        ),
        (
            "coalesce",
            FunctionSpec(func=_fn_coalesce, min_args=1, max_args=None),
            ComponentMetadata(
                kind="function",
                id="coalesce",
                label="Coalesce",
                description="Return the first non-null argument",
                parameter_schema={"type": "array", "minItems": 1},
                capabilities={"pure": True, "return_type": "any"},
            ),
        ),
    ]


def build_default_function_registry(*, freeze: bool = True) -> Registry[FunctionSpec]:
    """
    Create a fresh function registry populated with the v1 pure built-ins.

    Args:
        freeze (bool, optional): Freeze the registry before returning it.
            Defaults to True.

    Returns:
        Registry[FunctionSpec]: Populated registry instance.
    """
    registry: Registry[FunctionSpec] = Registry(kind="function")
    for name, spec, metadata in _builtin_entries():
        registry.register(name, spec, metadata=metadata)
    if freeze:
        registry.freeze()
    return registry
