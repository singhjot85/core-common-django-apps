"""
Tests for bounded tracing, redaction, truncation, error survival, and concurrency.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest

from core.libraries.rules_engine.core.budget import ExecutionLimits
from core.libraries.rules_engine.core.engine import RuleEngine
from core.libraries.rules_engine.core.exceptions import (
    ActionExecutionError,
    ExecutionLimitExceeded,
)
from core.libraries.rules_engine.core.tracing import TraceCollector, TraceLevel

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.types import JSONObject, JSONValue


def _sample_rule() -> JSONObject:
    """
    Return a deterministic multi-state workflow exercising rules, mutations, and loops.
    """
    return {
        "dsl_version": 1,
        "initial_state": "init",
        "defaults": {"facts": {}, "output": {"count": 0, "note": "none"}},
        "states": {
            "init": {
                "rules": [
                    {
                        "id": "seed",
                        "then": [
                            {
                                "action": "set",
                                "target": "output.note",
                                "expression": "input.label",
                            },
                            {
                                "action": "set",
                                "target": "facts.target",
                                "expression": "input.target",
                            },
                        ],
                    }
                ],
                "next": "loop",
            },
            "loop": {
                "rules": [
                    {
                        "id": "inc",
                        "when": "output.count < facts.target",
                        "then": [
                            {
                                "action": "increment",
                                "target": "output.count",
                                "value": 1,
                            }
                        ],
                    }
                ],
                "transitions": [
                    {"when": "output.count < facts.target", "next": "loop"},
                    {"next": "done"},
                ],
            },
            "done": {"terminal": True},
        },
    }


class TestTraceLevelsAndContent:
    """
    Verify OFF/BASIC/DEBUG parity, ordering, visit IDs, and immutability.
    """

    def test_off_basic_debug_produce_identical_outputs_and_counters(self) -> None:
        """
        Trace verbosity never alters output, final state, visited path, or counters.
        """
        engine = RuleEngine()
        compiled = engine.compile(
            rule=_sample_rule(),
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )
        payload: JSONObject = {"label": "abc", "target": 2}

        off = engine.run(compiled, payload, trace_level=TraceLevel.OFF)
        basic = engine.run(compiled, payload, trace_level=TraceLevel.BASIC)
        debug = engine.run(compiled, payload, trace_level=TraceLevel.DEBUG)

        assert off.output == basic.output == debug.output == {"count": 2, "note": "abc"}
        assert off.final_state == basic.final_state == debug.final_state == "done"
        assert off.states_visited == basic.states_visited == debug.states_visited
        assert off.counters == basic.counters == debug.counters
        assert off.trace == ()
        assert len(basic.trace) > 0
        assert len(debug.trace) == len(basic.trace)
        assert [e.sequence for e in basic.trace] == list(range(len(basic.trace)))
        assert all(
            "new_value" not in e.data
            for e in basic.trace
            if e.event == "mutation_applied"
        )
        assert any(
            "new_value" in e.data for e in debug.trace if e.event == "mutation_applied"
        )

        visits = [e.data["visit"] for e in basic.trace if e.event == "state_entered"]
        assert visits == [1, 2, 3, 4]
        assert basic.trace[-1].event == "execution_completed"

        event = debug.trace[0]
        assert isinstance(event.data, MappingProxyType)
        exported = event.to_dict()
        exported["data"]["visit"] = 999  # type: ignore[index]
        assert event.data["visit"] == 1

    def test_action_executed_trace_events_include_action_index(self) -> None:
        """
        Issue #93 trace events record action_index for multi-action rules.
        """
        engine = RuleEngine()
        compiled = engine.compile(
            rule=_sample_rule(),
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        result = engine.run(
            compiled,
            {"label": "abc", "target": 1},
            trace_level=TraceLevel.BASIC,
        )
        init_actions = [
            e
            for e in result.trace
            if e.event == "action_executed" and e.state == "init"
        ]

        assert [e.data["action_index"] for e in init_actions] == [0, 1]
        init_mutations = [
            e
            for e in result.trace
            if e.event == "mutation_applied" and e.state == "init"
        ]
        assert [e.data["action_index"] for e in init_mutations] == [0, 1]


class TestTraceRedactionTruncationAndErrors:
    """
    Verify redaction callbacks, non-fatal truncation, and failure trace survival.
    """

    def test_redaction_callback_sanitizes_debug_trace_values(self) -> None:
        """
        Trace redactor masks sensitive values before storing and sizing events.
        """
        engine = RuleEngine()
        compiled = engine.compile(
            rule=_sample_rule(),
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        def redact(data: dict[str, JSONValue]) -> dict[str, JSONValue]:
            """
            Replace any new_value field with a redacted placeholder.
            """
            if "new_value" in data:
                data["new_value"] = "***"
            return data

        result = engine.run(
            compiled,
            {"label": "masked-value", "target": 1},
            trace_level=TraceLevel.DEBUG,
            trace_redactor=redact,
        )

        assert all("masked-value" not in str(event.to_dict()) for event in result.trace)
        assert any(
            event.data.get("new_value") == "***"
            for event in result.trace
            if event.event == "mutation_applied"
        )

    def test_truncation_by_event_and_byte_caps_is_non_fatal_and_keeps_budgets(
        self,
    ) -> None:
        """
        Trace count/byte overflow sets truncated=True without disabling budgets.
        """
        engine = RuleEngine()
        compiled = engine.compile(
            rule=_sample_rule(),
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        by_events = engine.run(
            compiled,
            {"label": "ok", "target": 2},
            trace_level=TraceLevel.BASIC,
            limits={"max_trace_events": 3},
        )
        assert by_events.output == {"count": 2, "note": "ok"}
        assert by_events.trace_truncated is True
        assert len(by_events.trace) == 3

        by_bytes = engine.run(
            compiled,
            {"label": "ok", "target": 2},
            trace_level=TraceLevel.BASIC,
            limits={"max_trace_bytes": 120},
        )
        assert by_bytes.output == {"count": 2, "note": "ok"}
        assert by_bytes.trace_truncated is True
        assert len(by_bytes.trace) <= 2

        with pytest.raises(ExecutionLimitExceeded) as exc_info:
            engine.run(
                compiled,
                {"label": "ok", "target": 10},
                trace_level=TraceLevel.BASIC,
                limits={"max_trace_events": 2, "max_state_visits": 4},
            )
        assert exc_info.value.code == "limit_exceeded_state_visits"
        assert exc_info.value.details is not None
        assert exc_info.value.details["trace_truncated"] is True

    def test_failed_execution_preserves_bounded_trace_when_enabled(self) -> None:
        """
        Failing rules attach trace events when enabled and omit them when OFF.
        """
        engine = RuleEngine()
        compiled = engine.compile(
            rule={
                "dsl_version": 1,
                "initial_state": "boom",
                "states": {
                    "boom": {
                        "rules": [
                            {
                                "id": "fail_now",
                                "then": [
                                    {
                                        "action": "raise",
                                        "message": "stop",
                                        "code": "stop_code",
                                    }
                                ],
                            }
                        ],
                        "terminal": True,
                    }
                },
            },
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        with pytest.raises(ActionExecutionError) as basic_exc:
            engine.run(compiled, {}, trace_level=TraceLevel.BASIC)
        assert basic_exc.value.details is not None
        assert basic_exc.value.details["states_visited"] == ["boom"]
        trace_list = basic_exc.value.details["trace"]
        assert isinstance(trace_list, list)
        assert trace_list[-1]["event"] == "execution_failed"  # type: ignore[index]

        with pytest.raises(ActionExecutionError) as off_exc:
            engine.run(compiled, {}, trace_level=TraceLevel.OFF)
        assert off_exc.value.details is not None
        assert "trace" not in off_exc.value.details

    def test_trace_collector_byte_size_tracks_recorded_events(self) -> None:
        """
        TraceCollector tracks event_count, byte_size, and ignores debug at BASIC level.
        """
        collector = TraceCollector(TraceLevel.BASIC, max_events=5, max_bytes=10_000)
        collector.record("debug_only", min_level=TraceLevel.DEBUG)
        assert collector.event_count == 0
        assert collector.byte_size == 0

        collector.record("basic_evt", state="s1", data={"k": "v"})
        assert collector.event_count == 1
        assert collector.byte_size > 0
        assert collector.is_debug is False


class TestConcurrentCompiledRuleReuse:
    """
    Verify parallel execution of one CompiledRule isolates all runtime state.
    """

    def test_concurrent_runs_share_compiled_rule_without_cross_talk(self) -> None:
        """
        Threads sharing one CompiledRule keep isolated context, trace, history, and output.
        """
        engine = RuleEngine(hard_limits=ExecutionLimits(max_state_visits=20))
        rule = _sample_rule()
        rule["conflict_policy"] = "raise_on_conflict"
        compiled = engine.compile(
            rule=rule,
            config={},
            input_schema={"type": "object"},
            output_schema={"type": "object"},
        )

        def invoke(idx: int) -> tuple[int, JSONObject, tuple[str, ...], int]:
            """
            Execute compiled plan for one worker input index.
            """
            target = (idx % 4) + 1
            label = f"lbl-{idx}"
            result = engine.run(
                compiled,
                {"label": label, "target": target},
                trace_level=TraceLevel.DEBUG if idx % 2 == 0 else TraceLevel.BASIC,
            )
            return idx, result.output, result.states_visited, len(result.trace)

        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(invoke, range(60)))

        for idx, output, visited, trace_len in outcomes:
            target = (idx % 4) + 1
            assert output == {"count": target, "note": f"lbl-{idx}"}
            assert visited == ("init", *(["loop"] * target), "done")
            assert trace_len > 0
