"""
Concurrency tests verifying shared compiled expressions stay isolated across threads.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from core.libraries.rules_engine.core.expressions import ExpressionEngine
from core.libraries.rules_engine.core.memory import WorkingMemory
from core.libraries.rules_engine.tests.core.conftest import FakeBudget


class TestExpressionConcurrency:
    """
    Verify parallel evaluation shares compiled plans without cross-context leakage.
    """

    def test_parallel_evaluations_are_isolated(self) -> None:
        """
        Concurrent threads evaluating one CompiledExpression see only their own memory.
        """
        engine = ExpressionEngine()
        compiled = engine.compile("input.amount * config.multiplier + sum(input.items)")

        def run_case(idx: int) -> tuple[int, object]:
            memory = WorkingMemory(
                payload={"amount": idx, "items": [idx, idx + 1]},
                config={"multiplier": 10},
            )
            budget = FakeBudget()
            result = engine.evaluate(compiled, memory.as_read_only(), budget=budget)
            return idx, result

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(run_case, range(1, 51)))

        for idx, value in results:
            assert value == idx * 10 + idx + (idx + 1)
