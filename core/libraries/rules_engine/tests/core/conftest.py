"""
Shared test fixtures and fake Budget implementation for rules engine tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.exceptions import ExecutionLimitExceeded
from core.libraries.rules_engine.core.expressions import ExpressionEngine
from core.libraries.rules_engine.core.memory import WorkingMemory

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.types import JSONValue


@dataclass
class FakeBudget:
    """
    In-memory Budget test double enforcing optional counter and checkpoint caps.
    """

    max_counters: dict[str, int] = field(default_factory=dict)
    max_checkpoints: int | None = None
    counters: dict[str, int] = field(default_factory=dict)
    checkpoints: int = 0
    checked_values: list[JSONValue] = field(default_factory=list)

    def consume(self, counter: str, amount: int = 1) -> None:
        """
        Increment ``counter`` and raise when it exceeds its configured cap.
        """
        new_total = self.counters.get(counter, 0) + amount
        cap = self.max_counters.get(counter)
        if cap is not None and new_total > cap:
            raise ExecutionLimitExceeded(
                f"Budget counter '{counter}' exceeded cap {cap}.",
                code=f"budget_{counter}_exceeded",
            )
        self.counters[counter] = new_total

    def checkpoint(self) -> None:
        """
        Record a checkpoint and raise when ``max_checkpoints`` is exceeded.
        """
        self.checkpoints += 1
        if self.max_checkpoints is not None and self.checkpoints > self.max_checkpoints:
            raise ExecutionLimitExceeded(
                f"Budget checkpoint cap {self.max_checkpoints} exceeded.",
                code="budget_checkpoints_exceeded",
            )

    def check_value(self, value: JSONValue) -> None:
        """
        Record values passed through the budget check hook.
        """
        self.checked_values.append(value)


@pytest.fixture
def fake_budget() -> FakeBudget:
    """
    Provide a fresh permissive FakeBudget instance.
    """
    return FakeBudget()


@pytest.fixture
def engine() -> ExpressionEngine:
    """
    Provide an ExpressionEngine using the default frozen function registry.
    """
    return ExpressionEngine()


@pytest.fixture
def sample_memory() -> WorkingMemory:
    """
    Provide isolated working memory populated with generic test fixtures.
    """
    return WorkingMemory(
        payload={
            "amount": 150,
            "price": 25,
            "quantity": 4,
            "active": True,
            "blocked": False,
            "category": "a",
            "note": None,
            "values": [10, 20, 30],
            "order": {"amount": 250, "tag": "vip"},
            "items": [{"price": 12.5}, {"price": 7.5}],
        },
        config={"threshold": 100, "max_total": 500, "allowed_categories": ["a", "b"]},
        defaults={
            "facts": {"total": 100, "key.with.dot": "dotted", "flag": True},
            "output": {"status": "pending"},
        },
    )
