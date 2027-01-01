"""
Security and limit-enforcement tests for the AST expression compiler/evaluator.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    InvalidExpressionError,
)
from core.libraries.rules_engine.core.expressions import (
    ExpressionEngine,
    ExpressionLimits,
)

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.memory import WorkingMemory
    from core.libraries.rules_engine.tests.core.conftest import FakeBudget


class TestExpressionSecurity:
    """
    Verify unsafe syntax, reflection, dead-branch tricks, and allocation bombs fail.
    """

    @pytest.mark.parametrize(
        "source",
        [
            "__import__('os').system('id')",
            "input.__class__.__mro__",
            "input.keys()",
            "(lambda x: x)(1)",
            "[x for x in input.values]",
            "{x: x for x in input.values}",
            "(x := 1)",
            "f'{input.amount}'",
            "{1, 2, 3}",
            "b'bytes'",
            "input.values[0:1]",
            "{**input}",
            "{1: 'non-string-key'}",
            "2 ** 100",
            "1 << 100",
            "1 | 2",
            "~1",
            "1 is 1",
            "1e309",
            "len(input.values, extra=1)",
            "len(*input.values)",
            "False and input.__class__",
            "1 if True else unknown_fn()",
            "other_global",
            "__builtins__",
            "1 +",
        ],
    )
    def test_rejects_unsafe_or_unsupported_syntax(
        self,
        engine: ExpressionEngine,
        source: str,
    ) -> None:
        """
        Disallowed AST nodes, non-finite literals, reflection, and syntax errors fail.
        """
        with pytest.raises(InvalidExpressionError):
            engine.compile(source)

    def test_rejects_non_string_and_oversized_source_depth_and_nodes(self) -> None:
        """
        Compiler enforces source type, length, AST depth, node count, and literal bounds.
        """
        tight = ExpressionEngine(
            limits=ExpressionLimits(
                max_source_length=25,
                max_ast_depth=4,
                max_ast_nodes=6,
                max_literal_string_length=5,
                max_literal_collection_size=2,
                max_int_bits=8,
            )
        )

        with pytest.raises(ExecutionLimitExceeded):
            tight.compile(123)  # type: ignore[arg-type]
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("1 + " * 10 + "1")
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("[[[[[1]]]]]")
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("1+2+3+4+5")
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("'abcdef'")
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("[1, 2, 3]")
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("{'a':1,'b':2,'c':3}")
        with pytest.raises(ExecutionLimitExceeded):
            tight.compile("1024")

    @pytest.mark.parametrize(
        "source",
        [
            "'a' * 100000000",
            "100000000 * 'a'",
            "[1] * 1000",
            "'a' * 60 + 'b' * 60",
            "[1] * 60 + [2] * 60",
        ],
    )
    def test_rejects_allocation_bomb_before_allocating(
        self,
        sample_memory: WorkingMemory,
        fake_budget: FakeBudget,
        source: str,
    ) -> None:
        """
        Sequence concat and repetition check estimated size before allocating memory.
        """
        bounded = ExpressionEngine(
            limits=ExpressionLimits(max_sequence_result_length=100)
        )
        compiled = bounded.compile(source)

        with pytest.raises(ExecutionLimitExceeded):
            bounded.evaluate(
                compiled,
                sample_memory.as_read_only(),
                budget=fake_budget,
            )

    def test_rejects_integer_result_overflow(
        self,
        sample_memory: WorkingMemory,
        fake_budget: FakeBudget,
    ) -> None:
        """
        Integer arithmetic exceeding max_int_bits raises ExecutionLimitExceeded.
        """
        bounded = ExpressionEngine(limits=ExpressionLimits(max_int_bits=8))
        compiled = bounded.compile("200 * 200")

        with pytest.raises(ExecutionLimitExceeded):
            bounded.evaluate(
                compiled,
                sample_memory.as_read_only(),
                budget=fake_budget,
            )
