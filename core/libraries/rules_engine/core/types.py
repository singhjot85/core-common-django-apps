"""
Shared types and protocols for the rules engine foundations.

Defines JSON-compatible value aliases, token paths, structured validation
issues, read-only memory and budget protocols, and shared budget counter
names consumed by Core Engine 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypeAlias

if TYPE_CHECKING:
    from collections.abc import Mapping

JSONScalar: TypeAlias = bool | int | float | str | None
JSONValue: TypeAlias = JSONScalar | list["JSONValue"] | dict[str, "JSONValue"]
JSONObject: TypeAlias = dict[str, JSONValue]
PathSegment: TypeAlias = str | int
Path: TypeAlias = tuple[PathSegment, ...]

BUDGET_EXPRESSION_OPERATIONS = "expression_operations"
BUDGET_ALLOCATIONS = "allocations"
BUDGET_COLLECTION_ITEMS = "collection_items"


@dataclass(frozen=True)
class ValidationIssue:
    """
    Structured diagnostic describing a single validation or schema failure.

    Uses JSON Pointer syntax for ``path`` and omits raw sensitive values
    from ``details`` by default.
    """

    code: str
    message: str
    path: str
    details: Mapping[str, JSONValue] | None = None


class ReadOnlyMemory(Protocol):
    """
    Read-only view of invocation working memory exposed to expression evaluation.
    """

    def read(self, path: Path | str) -> JSONValue:
        """
        Return an isolated copy of the value stored at ``path``.
        """
        ...


class Budget(Protocol):
    """
    Cooperative execution budget enforced during expression evaluation.

    Core Engine 2 supplies the concrete implementation. Foundations tests
    use a fake implementation to verify counter consumption and checks.
    """

    def consume(self, counter: str, amount: int = 1) -> None:
        """
        Charge ``amount`` units against the named budget ``counter``.
        """
        ...

    def checkpoint(self) -> None:
        """
        Verify time or cancellation limits at a safe evaluation boundary.
        """
        ...

    def check_value(self, value: JSONValue) -> None:
        """
        Verify that a produced or read ``value`` stays within budget limits.
        """
        ...
