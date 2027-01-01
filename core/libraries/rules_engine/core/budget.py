"""
Cooperative execution limits and runtime budget tracking for Core Engine 2.

Defines hard-cap limits, tightening-only overrides, and ``ExecutionBudget``
implementing Core 1's ``Budget`` protocol for expressions, mutations, and
workflow state-machine execution.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    InvalidDefinitionError,
)
from core.libraries.rules_engine.core.schemas.json_validation import (
    JSONLimits,
    join_json_pointer,
    validate_json_value,
)
from core.libraries.rules_engine.core.types import (
    BUDGET_ALLOCATIONS,
    BUDGET_COLLECTION_ITEMS,
    BUDGET_EXPRESSION_OPERATIONS,
    ValidationIssue,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from core.libraries.rules_engine.core.types import JSONValue

BUDGET_STATE_VISITS = "state_visits"
BUDGET_RULES_EVALUATED = "rules_evaluated"
BUDGET_ACTIONS_EXECUTED = "actions_executed"
BUDGET_TRANSITIONS_EVALUATED = "transitions_evaluated"
BUDGET_MUTATIONS = "mutations"

_COUNTER_TO_LIMIT_FIELD: dict[str, str] = {
    BUDGET_STATE_VISITS: "max_state_visits",
    BUDGET_RULES_EVALUATED: "max_rules_evaluated",
    BUDGET_ACTIONS_EXECUTED: "max_actions_executed",
    BUDGET_TRANSITIONS_EVALUATED: "max_transitions_evaluated",
    BUDGET_MUTATIONS: "max_mutations",
    BUDGET_EXPRESSION_OPERATIONS: "max_expression_operations",
    BUDGET_ALLOCATIONS: "max_allocations",
    BUDGET_COLLECTION_ITEMS: "max_collection_items",
}


def _is_positive_int(value: object) -> bool:
    """
    Return True for non-boolean integers greater than or equal to 1.
    """
    return not isinstance(value, bool) and isinstance(value, int) and value >= 1


def _raise_limit_issue(code: str, message: str, path: str) -> None:
    """
    Raise ``InvalidDefinitionError`` carrying one structured diagnostic issue.
    """
    issue = ValidationIssue(code=code, message=message, path=path)
    raise InvalidDefinitionError(message, code=code, issues=(issue,))


@dataclass(frozen=True)
class ExecutionLimitsOverride:
    """
    Optional tightening-only overrides for ``ExecutionLimits``.

    Every supplied field must be a positive integer and may not exceed the
    corresponding hard cap on the base ``ExecutionLimits`` instance.
    """

    max_state_visits: int | None = None
    max_rules_evaluated: int | None = None
    max_actions_executed: int | None = None
    max_transitions_evaluated: int | None = None
    max_mutations: int | None = None
    max_expression_operations: int | None = None
    max_allocations: int | None = None
    max_collection_items: int | None = None
    max_execution_ms: int | None = None
    max_trace_events: int | None = None
    max_trace_bytes: int | None = None
    max_json_depth: int | None = None
    max_json_nodes: int | None = None
    max_string_length: int | None = None
    max_collection_size: int | None = None
    max_int_bits: int | None = None

    def __post_init__(self) -> None:
        """
        Reject non-integer, boolean, zero, or negative override values.

        Raises:
            InvalidDefinitionError:
            - Any non-None override field is not a positive non-bool integer.
        """
        for field_info in fields(self):
            value = getattr(self, field_info.name)
            if value is not None and not _is_positive_int(value):
                _raise_limit_issue(
                    "invalid_limit_value",
                    f"Limit override '{field_info.name}' must be a positive integer.",
                    join_json_pointer("/limits", field_info.name),
                )

    @classmethod
    def from_mapping(
        cls,
        data: Mapping[str, JSONValue],
        *,
        base_path: str = "/limits",
    ) -> ExecutionLimitsOverride:
        """
        Parse and validate an override dictionary from DSL or caller input.

        Args:
            data (Mapping[str, JSONValue]): Mapping of limit names to positive ints.
            base_path (str, optional): RFC 6901 prefix for diagnostics. Defaults
                to ``"/limits"``.

        Returns:
            ExecutionLimitsOverride: Validated override object.

        Raises:
            InvalidDefinitionError:
            - ``data`` is not a mapping.
            - Any key is unknown.
            - Any value is not a positive non-bool integer.
        """
        if not isinstance(data, Mapping):
            _raise_limit_issue(
                "invalid_limits_type",
                "Limits override must be a JSON object.",
                base_path,
            )
        allowed = {item.name for item in fields(cls)}
        kwargs: dict[str, int] = {}
        for key, value in data.items():
            if key not in allowed:
                _raise_limit_issue(
                    "unknown_limit_field",
                    f"Unknown execution limit '{key}'.",
                    join_json_pointer(base_path, key),
                )
            if not _is_positive_int(value):
                _raise_limit_issue(
                    "invalid_limit_value",
                    f"Limit '{key}' must be a positive integer.",
                    join_json_pointer(base_path, key),
                )
            kwargs[key] = value  # type: ignore[assignment]  # validated by _is_positive_int
        return cls(**kwargs)


@dataclass(frozen=True)
class ExecutionLimits:
    """
    Mandatory safety bounds enforced for compilation and runtime execution.

    Rule-level and per-call overrides may tighten these values but can never
    raise them above the configured hard caps.
    """

    max_state_visits: int = 50
    max_rules_evaluated: int = 500
    max_actions_executed: int = 500
    max_transitions_evaluated: int = 200
    max_mutations: int = 500
    max_expression_operations: int = 50_000
    max_allocations: int = 10_000
    max_collection_items: int = 10_000
    max_execution_ms: int = 1_000
    max_trace_events: int = 1_000
    max_trace_bytes: int = 262_144
    max_json_depth: int = 32
    max_json_nodes: int = 10_000
    max_string_length: int = 65_536
    max_collection_size: int = 1_000
    max_int_bits: int = 256

    def __post_init__(self) -> None:
        """
        Ensure every configured execution limit is a positive non-bool integer.

        Raises:
            InvalidDefinitionError:
            - Any limit field is not a positive non-bool integer.
        """
        for field_info in fields(self):
            value = getattr(self, field_info.name)
            if not _is_positive_int(value):
                _raise_limit_issue(
                    "invalid_limit_value",
                    f"Limit '{field_info.name}' must be a positive integer.",
                    join_json_pointer("/limits", field_info.name),
                )

    def to_json_limits(self) -> JSONLimits:
        """
        Build a ``JSONLimits`` snapshot mirroring this instance's JSON bounds.

        Returns:
            JSONLimits: Structural JSON validation bounds derived from ``self``.
        """
        return JSONLimits(
            max_depth=self.max_json_depth,
            max_nodes=self.max_json_nodes,
            max_string_length=self.max_string_length,
            max_collection_size=self.max_collection_size,
            max_int_bits=self.max_int_bits,
        )

    def tighten(
        self,
        override: ExecutionLimitsOverride | Mapping[str, JSONValue] | None,
        *,
        base_path: str = "/limits",
    ) -> ExecutionLimits:
        """
        Return a new ``ExecutionLimits`` tightened by ``override``.

        Overrides may only lower or match existing hard caps; attempts to raise
        any limit fail with ``InvalidDefinitionError``.

        Args:
            override (ExecutionLimitsOverride | Mapping[str, JSONValue] | None):
                Optional tightening overrides.
            base_path (str, optional): RFC 6901 prefix for diagnostics. Defaults
                to ``"/limits"``.

        Returns:
            ExecutionLimits: Effective limits with overrides applied.

        Raises:
            InvalidDefinitionError:
            - Override is malformed or contains unknown fields.
            - Any override value exceeds the corresponding cap in ``self``.
        """
        if override is None:
            return self
        normalized = (
            override
            if isinstance(override, ExecutionLimitsOverride)
            else ExecutionLimitsOverride.from_mapping(override, base_path=base_path)
        )
        merged: dict[str, int] = {}
        for field_info in fields(self):
            name = field_info.name
            base_value: int = getattr(self, name)
            candidate: int | None = getattr(normalized, name)
            if candidate is not None and candidate > base_value:
                _raise_limit_issue(
                    "limit_override_loosens_cap",
                    f"Limit '{name}' override ({candidate}) exceeds hard cap ({base_value}).",
                    join_json_pointer(base_path, name),
                )
            merged[name] = base_value if candidate is None else candidate
        return ExecutionLimits(**merged)


DEFAULT_EXECUTION_LIMITS = ExecutionLimits()
EXECUTION_LIMIT_FIELD_NAMES: frozenset[str] = frozenset(
    item.name for item in fields(ExecutionLimits)
)


class ExecutionBudget:
    """
    Per-invocation cooperative budget implementing Core 1's ``Budget`` protocol.

    Tracks monotonic wall-clock time, named operation counters, and JSON value
    structural bounds. Raises ``ExecutionLimitExceeded`` as soon as any cap is
    reached.
    """

    def __init__(
        self,
        limits: ExecutionLimits = DEFAULT_EXECUTION_LIMITS,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """
        Initialize counters and start the monotonic deadline clock.

        Args:
            limits (ExecutionLimits, optional): Effective hard caps for this run.
                Defaults to ``DEFAULT_EXECUTION_LIMITS``.
            clock (Callable[[], float], optional): Monotonic clock function.
                Defaults to ``time.monotonic``.
        """
        self._limits = limits
        self._json_limits = limits.to_json_limits()
        self._clock = clock
        self._started_at = clock()
        self._counts: dict[str, int] = {
            counter: 0 for counter in _COUNTER_TO_LIMIT_FIELD
        }

    @property
    def limits(self) -> ExecutionLimits:
        """
        Return the immutable ``ExecutionLimits`` enforced by this budget.
        """
        return self._limits

    def consume(self, counter: str, amount: int = 1) -> None:
        """
        Charge ``amount`` units against the named budget ``counter``.

        Side effects:
        - Increments the in-memory usage count for ``counter``.

        Args:
            counter (str): Registered budget counter identifier.
            amount (int, optional): Non-negative integer units to charge.
                Defaults to 1.

        Raises:
            ExecutionLimitExceeded:
            - ``counter`` is unknown or ``amount`` is negative or non-integer.
            - Charging ``amount`` would exceed the configured cap.
        """
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise ExecutionLimitExceeded(
                "Budget charge amount must be a non-negative integer.",
                code="invalid_budget_amount",
            )
        limit_field = _COUNTER_TO_LIMIT_FIELD.get(counter)
        if limit_field is None:
            raise ExecutionLimitExceeded(
                f"Unknown budget counter '{counter}'.",
                code="unknown_budget_counter",
            )
        cap: int = getattr(self._limits, limit_field)
        next_total = self._counts[counter] + amount
        if next_total > cap:
            raise ExecutionLimitExceeded(
                f"Execution limit '{counter}' exceeded ({cap}).",
                code=f"limit_exceeded_{counter}",
                details={"counter": counter, "limit": cap, "attempted": next_total},
            )
        self._counts[counter] = next_total

    def checkpoint(self) -> None:
        """
        Verify that elapsed monotonic runtime has not exceeded ``max_execution_ms``.

        Raises:
            ExecutionLimitExceeded:
            - Elapsed wall-clock time exceeds ``limits.max_execution_ms``.
        """
        elapsed_ms = (self._clock() - self._started_at) * 1000.0
        if elapsed_ms > self._limits.max_execution_ms:
            raise ExecutionLimitExceeded(
                f"Execution time limit of {self._limits.max_execution_ms}ms exceeded.",
                code="limit_exceeded_time",
                details={
                    "counter": "execution_ms",
                    "limit": self._limits.max_execution_ms,
                },
            )

    def check_value(self, value: JSONValue) -> None:
        """
        Validate that ``value`` stays within JSON compatibility and size caps.

        Args:
            value (JSONValue): Value read from memory or produced during execution.

        Raises:
            ExecutionLimitExceeded: ``value`` exceeds configured JSON limits.
            SchemaValidationError: ``value`` contains non-JSON or non-finite data.
        """
        validate_json_value(value, limits=self._json_limits)

    def snapshot(self) -> dict[str, int]:
        """
        Return a copy of all current counter totals.

        Returns:
            dict[str, int]: Mapping from counter name to consumed units.
        """
        return dict(self._counts)
