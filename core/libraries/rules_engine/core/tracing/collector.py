"""
Bounded execution tracing with optional redaction for Core Engine 2.

Trace collection is strictly observational: overflow sets ``truncated=True``
without raising exceptions or disabling execution budgets.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from core.libraries.rules_engine.core.types import JSONValue


class TraceLevel(str, Enum):
    """
    Verbosity levels controlling which execution events are recorded.
    """

    OFF = "off"
    BASIC = "basic"
    DEBUG = "debug"


@dataclass(frozen=True)
class TraceEvent:
    """
    Immutable diagnostic entry emitted during workflow execution.

    Attributes:
        sequence (int): Zero-based monotonic sequence index within the run.
        event (str): Stable event identifier (for example, ``"state_entered"``).
        state (str | None): State name associated with the event, if any.
        rule_id (str | None): Atomic rule ID associated with the event, if any.
        data (Mapping[str, JSONValue]): Read-only copy of event metadata.
    """

    sequence: int
    event: str
    state: str | None = None
    rule_id: str | None = None
    data: Mapping[str, JSONValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """
        Deep-copy and freeze event metadata so recorded traces stay immutable.
        """
        frozen = MappingProxyType(copy.deepcopy(dict(self.data)))
        object.__setattr__(self, "data", frozen)

    def to_dict(self) -> dict[str, JSONValue]:
        """
        Return a JSON-serializable copy of this trace event.

        Returns:
            dict[str, JSONValue]: Plain dictionary representation of the event.
        """
        return {
            "sequence": self.sequence,
            "event": self.event,
            "state": self.state,
            "rule_id": self.rule_id,
            "data": copy.deepcopy(dict(self.data)),
        }


class TraceCollector:
    """
    Bounded per-invocation trace recorder supporting optional value redaction.

    Enforces ``max_events`` and ``max_bytes`` caps. Once either cap would be
    exceeded, ``truncated`` becomes ``True`` and subsequent events are ignored.
    """

    def __init__(
        self,
        level: TraceLevel = TraceLevel.OFF,
        *,
        max_events: int = 1_000,
        max_bytes: int = 262_144,
        redactor: Callable[[dict[str, JSONValue]], dict[str, JSONValue]] | None = None,
    ) -> None:
        """
        Initialize a fresh collector for a single workflow invocation.

        Args:
            level (TraceLevel, optional): Recording verbosity. Defaults to
                ``TraceLevel.OFF``.
            max_events (int, optional): Maximum number of events to keep.
                Defaults to 1_000.
            max_bytes (int, optional): Maximum serialized byte budget.
                Defaults to 262_144.
            redactor (Callable | None, optional): Optional hook receiving a
                deep-copied event payload dict and returning a redacted dict.
                Defaults to None.
        """
        self._level = level
        self._max_events = max_events
        self._max_bytes = max_bytes
        self._redactor = redactor
        self._events: list[TraceEvent] = []
        self._bytes = 0
        self._truncated = False

    @property
    def level(self) -> TraceLevel:
        """
        Return the active ``TraceLevel``.
        """
        return self._level

    @property
    def is_debug(self) -> bool:
        """
        Return True when ``TraceLevel.DEBUG`` is active.
        """
        return self._level == TraceLevel.DEBUG

    @property
    def truncated(self) -> bool:
        """
        Return True if event count or byte caps dropped at least one event.
        """
        return self._truncated

    @property
    def event_count(self) -> int:
        """
        Return the number of recorded trace events.
        """
        return len(self._events)

    @property
    def byte_size(self) -> int:
        """
        Return the cumulative serialized byte size of recorded events.
        """
        return self._bytes

    def _should_record(self, min_level: TraceLevel) -> bool:
        """
        Return True when tracing is enabled at or above ``min_level``.
        """
        if self._level == TraceLevel.OFF or self._truncated:
            return False
        if min_level == TraceLevel.DEBUG:
            return self._level == TraceLevel.DEBUG
        return True

    def record(
        self,
        event: str,
        *,
        state: str | None = None,
        rule_id: str | None = None,
        data: Mapping[str, JSONValue] | None = None,
        min_level: TraceLevel = TraceLevel.BASIC,
    ) -> None:
        """
        Append a bounded trace event unless disabled or truncated.

        Side effects:
        - Appends a ``TraceEvent`` in memory or sets ``truncated=True`` when
          ``max_events`` or ``max_bytes`` would be exceeded.
        - Never raises on overflow and never logs to external sinks.

        Args:
            event (str): Stable event name.
            state (str | None, optional): Current state name. Defaults to None.
            rule_id (str | None, optional): Current atomic rule ID. Defaults to None.
            data (Mapping[str, JSONValue] | None, optional): Event payload.
                Defaults to None.
            min_level (TraceLevel, optional): Minimum level required to emit
                this event. Defaults to ``TraceLevel.BASIC``.
        """
        if not self._should_record(min_level):
            return
        if len(self._events) >= self._max_events:
            self._truncated = True
            return
        payload: dict[str, JSONValue] = (
            {} if data is None else copy.deepcopy(dict(data))
        )
        if self._redactor is not None:
            payload = copy.deepcopy(self._redactor(payload))
        entry = TraceEvent(
            sequence=len(self._events),
            event=event,
            state=state,
            rule_id=rule_id,
            data=payload,
        )
        encoded = json.dumps(
            entry.to_dict(),
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        if self._bytes + len(encoded) > self._max_bytes:
            self._truncated = True
            return
        self._events.append(entry)
        self._bytes += len(encoded)

    def snapshot(self) -> tuple[TraceEvent, ...]:
        """
        Return an immutable tuple of recorded events in emission order.

        Returns:
            tuple[TraceEvent, ...]: Snapshot of recorded events.
        """
        return tuple(self._events)
