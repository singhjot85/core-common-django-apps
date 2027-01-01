"""
Unit tests for expression compilation, evaluation semantics, and budget hooks.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    ExpressionEvaluationError,
    InvalidExpressionError,
    PathNotFoundError,
    PathResolutionError,
)
from core.libraries.rules_engine.core.expressions import (
    ExpressionEngine,
)
from core.libraries.rules_engine.core.registries import (
    ComponentMetadata,
    FunctionSpec,
    build_default_function_registry,
)
from core.libraries.rules_engine.core.types import BUDGET_EXPRESSION_OPERATIONS
from core.libraries.rules_engine.tests.core.conftest import FakeBudget

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.memory import WorkingMemory


class TestExpressionSemantics:
    """
    Verify operators, comparisons, short-circuiting, null handling, and built-ins.
    """

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("input.amount > config.threshold and input.active", True),
            ("input.active and not input.blocked", True),
            ("input.price * input.quantity", 100),
            ("facts.total + 1", 101),
            ("input.order.amount - input.amount", 100),
            ("input.items[0].price + input.items[1].price", 20.0),
            ("input['order']['tag']", "vip"),
            ("100 <= facts.total <= 500", True),
            ("100 > facts.total > 50", False),
            ("'ab' + 'cd'", "abcd"),
            ("[1, 2] + [3, 4]", [1, 2, 3, 4]),
            ("'ab' * 3", "ababab"),
            ("3 * 'x'", "xxx"),
            ("[1, 2] * 2", [1, 2, 1, 2]),
            ("'ab' * 0", ""),
            ("'ab' * -2", ""),
            ("+5", 5),
            ("-5", -5),
            ("10 // 3", 3),
            ("10 % 3", 1),
            ("'apple' < 'banana'", True),
            ("'apple' <= 'apple'", True),
            ("'zebra' > 'apple'", True),
            ("'zebra' >= 'zebra'", True),
            ('{"a": 1, "b": True} == {"b": True, "a": 1}', True),
            ('{"a": 1} == {"a": True}', False),
            ('{"a": 1} == {"a": 1, "b": 2}', False),
            ("[1, True] == [1, 1]", False),
            ("[1, 2] != [1, 3]", True),
            ("'ell' in 'hello'", True),
            ("'z' not in 'hello'", True),
            ("'tag' in input.order", True),
            ("True in [1, 2]", False),
            ("input.category in config.allowed_categories", True),
            ("input.category not in ['x', 'y']", True),
            ('"high" if facts.total > 50 else "normal"', "high"),
            ("sum(input.values) + len(input.values)", 63),
            ("between(input.amount, 100, 200)", True),
            ("coalesce(input.note, 'fallback')", "fallback"),
            ("coalesce('present', 'fallback')", "present"),
            ('{"k": input.amount, "tags": ["a", "b"]}', {"k": 150, "tags": ["a", "b"]}),
            ("True == 1", False),
        ],
    )
    def test_evaluates_valid_expressions(
        self,
        engine: ExpressionEngine,
        sample_memory: WorkingMemory,
        fake_budget: FakeBudget,
        source: str,
        expected: object,
    ) -> None:
        """
        Reference and core expressions evaluate deterministically to JSON values.
        """
        compiled = engine.compile(source)
        result = engine.evaluate(
            compiled,
            sample_memory.as_read_only(),
            budget=fake_budget,
        )

        assert result == expected
        assert fake_budget.counters[BUDGET_EXPRESSION_OPERATIONS] >= 1
        assert fake_budget.checkpoints >= 1

    def test_short_circuit_skips_missing_right_branch(
        self,
        engine: ExpressionEngine,
        sample_memory: WorkingMemory,
        fake_budget: FakeBudget,
    ) -> None:
        """
        Logical and/or and ternary skip evaluating the untaken branch.
        """
        view = sample_memory.as_read_only()

        assert (
            engine.evaluate(
                engine.compile("input.blocked and input.missing_key"),
                view,
                budget=fake_budget,
            )
            is False
        )
        assert (
            engine.evaluate(
                engine.compile("input.active or input.missing_key"),
                view,
                budget=fake_budget,
            )
            is True
        )
        assert (
            engine.evaluate(
                engine.compile("1 if input.active else input.missing_key"),
                view,
                budget=fake_budget,
            )
            == 1
        )

    def test_chained_comparison_evaluates_middle_once_and_short_circuits(
        self,
        sample_memory: WorkingMemory,
    ) -> None:
        """
        Chained comparisons evaluate middle operands once and short-circuit on False.
        """
        calls: list[str] = []

        def probe(args: object) -> object:
            assert isinstance(args, list)
            calls.append(str(args[0]))
            return args[1]

        reg = build_default_function_registry(freeze=False)
        reg.register(
            "probe",
            FunctionSpec(func=probe, min_args=2, max_args=2),
            metadata=ComponentMetadata(
                kind="function",
                id="probe",
                label="Probe",
                description="Record call label and return value",
                parameter_schema={"type": "array", "minItems": 2, "maxItems": 2},
                capabilities={"pure": True},
            ),
        )
        reg.freeze()
        custom_engine = ExpressionEngine(function_registry=reg)
        view = sample_memory.as_read_only()

        assert (
            custom_engine.evaluate(
                custom_engine.compile("probe('a', 1) < probe('b', 2) < probe('c', 3)"),
                view,
                budget=FakeBudget(),
            )
            is True
        )
        assert calls == ["a", "b", "c"]

        calls.clear()
        assert (
            custom_engine.evaluate(
                custom_engine.compile("probe('a', 5) < probe('b', 2) < probe('c', 3)"),
                view,
                budget=FakeBudget(),
            )
            is False
        )
        assert calls == ["a", "b"]

    @pytest.mark.parametrize(
        "bad",
        [
            "1 and True",
            "False or 1",
            "not 0",
            "+True",
            "-'abc'",
            "'a' if 1 else 'b'",
            "True + 1",
            "'a' + 1",
            "'a' * 'b'",
            "'a' * True",
            "10 - 'a'",
            "10 / 0",
            "10 // 0",
            "10 % 0",
            "1e308 * 10",
            "1 < 'a'",
            "1 in 123",
            "1 in 'abc'",
            "1 in input.order",
        ],
    )
    def test_strict_boolean_numeric_and_comparison_errors(
        self,
        engine: ExpressionEngine,
        sample_memory: WorkingMemory,
        fake_budget: FakeBudget,
        bad: str,
    ) -> None:
        """
        Type mismatches, bool math, overflows, and divide-by-zero raise errors.
        """
        with pytest.raises(ExpressionEvaluationError):
            engine.evaluate(
                engine.compile(bad),
                sample_memory.as_read_only(),
                budget=fake_budget,
            )

    @pytest.mark.parametrize(
        ("source", "exc_type"),
        [
            ("coalesce(input.does_not_exist, 'fallback')", PathNotFoundError),
            ("input.order.missing", PathNotFoundError),
            ("input.amount.missing", PathResolutionError),
            ("input.order['missing']", PathNotFoundError),
            ("input.order[0]", PathResolutionError),
            ("input.values[99]", PathNotFoundError),
            ("input.values[True]", PathResolutionError),
            ("input.values['a']", PathResolutionError),
            ("input.amount[0]", PathResolutionError),
        ],
    )
    def test_attribute_and_subscript_errors(
        self,
        engine: ExpressionEngine,
        sample_memory: WorkingMemory,
        fake_budget: FakeBudget,
        source: str,
        exc_type: type[Exception],
    ) -> None:
        """
        Invalid attribute and subscript lookups raise PathNotFound/PathResolution errors.
        """
        with pytest.raises(exc_type):
            engine.evaluate(
                engine.compile(source),
                sample_memory.as_read_only(),
                budget=fake_budget,
            )

    def test_compile_rejects_unknown_function_and_bad_arity(
        self,
        engine: ExpressionEngine,
    ) -> None:
        """
        Unknown function names and wrong argument counts fail at compile time.
        """
        with pytest.raises(InvalidExpressionError, match="Unknown function"):
            engine.compile("eval('1')")
        with pytest.raises(InvalidExpressionError, match="argument"):
            engine.compile("between(1, 2)")

    def test_budget_limits_abort_evaluation(
        self,
        engine: ExpressionEngine,
        sample_memory: WorkingMemory,
    ) -> None:
        """
        FakeBudget caps abort evaluation with ExecutionLimitExceeded.
        """
        tight_budget = FakeBudget(max_counters={BUDGET_EXPRESSION_OPERATIONS: 2})
        compiled = engine.compile("input.price * input.quantity + 10")

        with pytest.raises(ExecutionLimitExceeded):
            engine.evaluate(
                compiled,
                sample_memory.as_read_only(),
                budget=tight_budget,
            )
