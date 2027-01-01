"""
Compile-time and runtime safety limits for expression handling.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.libraries.rules_engine.core.exceptions import ExecutionLimitExceeded


@dataclass(frozen=True)
class ExpressionLimits:
    """
    Configurable bounds enforced during expression compilation and evaluation.
    """

    max_source_length: int = 4_096
    max_ast_nodes: int = 256
    max_ast_depth: int = 32
    max_literal_string_length: int = 4_096
    max_literal_collection_size: int = 256
    max_int_bits: int = 256
    max_sequence_result_length: int = 10_000


DEFAULT_EXPRESSION_LIMITS = ExpressionLimits()


def check_source_size(source: str, limits: ExpressionLimits) -> None:
    """
    Reject non-string or oversized expression source text before parsing.
    """
    if not isinstance(source, str):
        raise ExecutionLimitExceeded(
            "Expression source must be a string.",
            code="invalid_expression_source",
        )
    if len(source) > limits.max_source_length:
        raise ExecutionLimitExceeded(
            f"Expression exceeds max length of {limits.max_source_length} characters.",
            code="expression_source_too_long",
        )


def check_int_bits(value: int, limits: ExpressionLimits) -> None:
    """
    Reject integers whose bit length exceeds ``max_int_bits``.
    """
    if value.bit_length() > limits.max_int_bits:
        raise ExecutionLimitExceeded(
            f"Integer exceeds max bit length of {limits.max_int_bits}.",
            code="expression_int_too_large",
        )
