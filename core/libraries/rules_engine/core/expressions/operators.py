"""
Strict, explicitly typed operators for the expression evaluator.

Numeric operations reject ``bool`` and non-finite results. Sequence
concatenation and repetition check estimated output size before allocating.
"""

from __future__ import annotations

import ast
import math
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    ExpressionEvaluationError,
)
from core.libraries.rules_engine.core.schemas.json_validation import is_finite_number
from core.libraries.rules_engine.core.types import BUDGET_ALLOCATIONS

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.expressions.limits import ExpressionLimits
    from core.libraries.rules_engine.core.types import Budget, JSONValue

ALLOWED_BINARY_OPS: tuple[type[ast.operator], ...] = (
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
)
ALLOWED_UNARY_OPS: tuple[type[ast.unaryop], ...] = (
    ast.UAdd,
    ast.USub,
    ast.Not,
)
ALLOWED_COMPARE_OPS: tuple[type[ast.cmpop], ...] = (
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
)


def _check_finite_number(
    value: int | float,
    limits: ExpressionLimits,
) -> int | float:
    """
    Validate finiteness for floats and bit-length bounds for integers.
    """
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ExpressionEvaluationError(
                "Arithmetic operation produced a non-finite float."
            )
        return value
    if value.bit_length() > limits.max_int_bits:
        raise ExecutionLimitExceeded(
            f"Integer result exceeds max bit length of {limits.max_int_bits}.",
            code="expression_int_too_large",
        )
    return value


def _check_seq_length(
    length: int,
    limits: ExpressionLimits,
    budget: Budget,
) -> None:
    """
    Verify estimated sequence allocation stays within limits and charge budget.
    """
    if length > limits.max_sequence_result_length:
        raise ExecutionLimitExceeded(
            f"Sequence result exceeds max length of {limits.max_sequence_result_length}.",
            code="sequence_allocation_too_large",
        )
    if length > 0:
        budget.consume(BUDGET_ALLOCATIONS, length)


def evaluate_unary_op(
    op_type: type[ast.unaryop],
    operand: JSONValue,
    limits: ExpressionLimits,
) -> JSONValue:
    """
    Evaluate an allowlisted unary operator with strict type checks.

    Args:
        op_type (type[ast.unaryop]): ``ast.Not``, ``ast.UAdd``, or ``ast.USub``.
        operand (JSONValue): Evaluated operand value.
        limits (ExpressionLimits): Bounds applied to numeric results.

    Returns:
        JSONValue: Negated boolean or signed finite number.

    Raises:
        ExpressionEvaluationError:
        - ``not`` receives a non-boolean operand.
        - ``+``/``-`` receives a non-number or ``bool``.
        ExecutionLimitExceeded:
        - Integer result exceeds ``max_int_bits``.
    """
    if op_type is ast.Not:
        if not isinstance(operand, bool):
            raise ExpressionEvaluationError(
                "Operator 'not' requires a boolean operand."
            )
        return not operand
    if not is_finite_number(operand):
        raise ExpressionEvaluationError(
            f"Unary operator '{op_type.__name__}' requires a finite number."
        )
    num: int | float = operand  # type: ignore[assignment]  # validated by is_finite_number
    result = num if op_type is ast.UAdd else -num
    return _check_finite_number(result, limits)


def _eval_add(
    left: JSONValue,
    right: JSONValue,
    limits: ExpressionLimits,
    budget: Budget,
) -> JSONValue:
    """
    Evaluate numeric addition or bounded string/list concatenation.
    """
    if is_finite_number(left) and is_finite_number(right):
        return _check_finite_number(left + right, limits)  # type: ignore[operator]  # validated by is_finite_number
    if isinstance(left, str) and isinstance(right, str):
        _check_seq_length(len(left) + len(right), limits, budget)
        return left + right
    if isinstance(left, list) and isinstance(right, list):
        _check_seq_length(len(left) + len(right), limits, budget)
        return left + right
    raise ExpressionEvaluationError(
        "Operator '+' requires two numbers, two strings, or two lists."
    )


def _eval_mult(
    left: JSONValue,
    right: JSONValue,
    limits: ExpressionLimits,
    budget: Budget,
) -> JSONValue:
    """
    Evaluate numeric multiplication or bounded sequence repetition.
    """
    if is_finite_number(left) and is_finite_number(right):
        return _check_finite_number(left * right, limits)  # type: ignore[operator]  # validated by is_finite_number
    seq, count = _extract_repeat_operands(left, right)
    if seq is not None and count is not None:
        estimated = max(0, count) * len(seq)
        _check_seq_length(estimated, limits, budget)
        return seq * count  # type: ignore[operator]  # seq is str|list, count is non-bool int
    raise ExpressionEvaluationError(
        "Operator '*' requires two numbers or a string/list and integer."
    )


def _extract_repeat_operands(
    left: JSONValue,
    right: JSONValue,
) -> tuple[str | list[JSONValue] | None, int | None]:
    """
    Return ``(sequence, count)`` when multiplying a string/list by a non-bool int.
    """
    if (
        isinstance(left, (str, list))
        and isinstance(right, int)
        and not isinstance(right, bool)
    ):
        return left, right
    if (
        isinstance(right, (str, list))
        and isinstance(left, int)
        and not isinstance(left, bool)
    ):
        return right, left
    return None, None


def _eval_numeric_op(
    op_type: type[ast.operator],
    left: JSONValue,
    right: JSONValue,
    limits: ExpressionLimits,
) -> JSONValue:
    """
    Evaluate ``-``, ``/``, ``//``, or ``%`` on two finite non-bool numbers.
    """
    if not (is_finite_number(left) and is_finite_number(right)):
        raise ExpressionEvaluationError(
            f"Operator '{op_type.__name__}' requires two finite numbers."
        )
    lhs: int | float = left  # type: ignore[assignment]  # validated by is_finite_number
    rhs: int | float = right  # type: ignore[assignment]  # validated by is_finite_number
    if op_type is ast.Sub:
        return _check_finite_number(lhs - rhs, limits)
    if rhs == 0:
        raise ExpressionEvaluationError("Division or modulo by zero.")
    if op_type is ast.Div:
        return _check_finite_number(lhs / rhs, limits)
    if op_type is ast.FloorDiv:
        return _check_finite_number(lhs // rhs, limits)
    return _check_finite_number(lhs % rhs, limits)


def evaluate_binary_op(
    op_type: type[ast.operator],
    left: JSONValue,
    right: JSONValue,
    limits: ExpressionLimits,
    budget: Budget,
) -> JSONValue:
    """
    Evaluate an allowlisted binary operator with strict type and bound checks.

    Checks estimated sequence length before allocating string/list results from
    ``+`` or ``*`` and charges ``BUDGET_ALLOCATIONS``.

    Args:
        op_type (type[ast.operator]): Allowlisted binary operator class.
        left (JSONValue): Evaluated left operand.
        right (JSONValue): Evaluated right operand.
        limits (ExpressionLimits): Bounds for numbers and sequence allocations.
        budget (Budget): Cooperative execution budget for allocation charging.

    Returns:
        JSONValue: Computed number, string, or list value.

    Raises:
        ExpressionEvaluationError:
        - Operand types are incompatible, include ``bool``, divide by zero, or
          produce a non-finite float.
        ExecutionLimitExceeded:
        - Integer bit length or estimated sequence length exceeds ``limits`` or
          budget caps.
    """
    if op_type is ast.Add:
        return _eval_add(left, right, limits, budget)
    if op_type is ast.Mult:
        return _eval_mult(left, right, limits, budget)
    return _eval_numeric_op(op_type, left, right, limits)


def _strict_equal(left: JSONValue, right: JSONValue) -> bool:
    """
    Compare JSON values for equality without equating ``bool`` with ``int``/``float``.
    """
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _strict_equal(a, b) for a, b in zip(left, right, strict=True)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return False
        return all(_strict_equal(left[k], right[k]) for k in left)
    return left == right


def _eval_ordering(
    op_type: type[ast.cmpop],
    left: JSONValue,
    right: JSONValue,
) -> bool:
    """
    Evaluate ``<``, ``<=``, ``>``, or ``>=`` on two numbers or two strings.
    """
    both_numbers = is_finite_number(left) and is_finite_number(right)
    both_strings = isinstance(left, str) and isinstance(right, str)
    if not (both_numbers or both_strings):
        raise ExpressionEvaluationError(
            f"Comparison '{op_type.__name__}' requires two numbers or two strings."
        )
    if op_type is ast.Lt:
        return left < right  # type: ignore[operator]  # both_numbers or both_strings
    if op_type is ast.LtE:
        return left <= right  # type: ignore[operator]  # both_numbers or both_strings
    if op_type is ast.Gt:
        return left > right  # type: ignore[operator]  # both_numbers or both_strings
    return left >= right  # type: ignore[operator]  # both_numbers or both_strings


def _eval_membership(left: JSONValue, right: JSONValue) -> bool:
    """
    Evaluate ``left in right`` for lists, strings, and object keys.
    """
    if isinstance(right, list):
        return any(_strict_equal(left, item) for item in right)
    if isinstance(right, str):
        if not isinstance(left, str):
            raise ExpressionEvaluationError(
                "Membership test in a string requires a string left operand."
            )
        return left in right
    if isinstance(right, dict):
        if not isinstance(left, str):
            raise ExpressionEvaluationError(
                "Membership test in an object requires a string left operand."
            )
        return left in right
    raise ExpressionEvaluationError(
        "Membership test requires a list, string, or object on the right."
    )


def evaluate_compare_op(
    op_type: type[ast.cmpop],
    left: JSONValue,
    right: JSONValue,
) -> bool:
    """
    Evaluate one comparison operator inside a simple or chained comparison.

    Equality never equates ``bool`` with ``int``/``float``. Ordering operators
    require either two finite numbers or two strings.

    Args:
        op_type (type[ast.cmpop]): Allowlisted comparison operator class.
        left (JSONValue): Evaluated left operand.
        right (JSONValue): Evaluated right operand.

    Returns:
        bool: Result of the comparison.

    Raises:
        ExpressionEvaluationError:
        - Ordering operands are not two numbers or two strings.
        - Membership container/key types are incompatible.
    """
    if op_type is ast.Eq:
        return _strict_equal(left, right)
    if op_type is ast.NotEq:
        return not _strict_equal(left, right)
    if op_type is ast.In:
        return _eval_membership(left, right)
    if op_type is ast.NotIn:
        return not _eval_membership(left, right)
    return _eval_ordering(op_type, left, right)
