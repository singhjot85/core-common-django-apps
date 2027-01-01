"""
Unit tests for WorkingMemory isolation and ReadOnlyMemoryView boundaries.
"""

from __future__ import annotations

import pytest

from core.libraries.rules_engine.core.exceptions import (
    ImmutableNamespaceError,
    InputValidationError,
    PathNotFoundError,
    SchemaValidationError,
)
from core.libraries.rules_engine.core.memory import WorkingMemory


class TestWorkingMemory:
    """
    Verify deep-copy isolation, immutable namespaces, and independent contexts.
    """

    def test_init_read_and_snapshot_copy_isolation(self) -> None:
        """
        Mutating caller inputs, read results, or snapshots never mutates storage.
        """
        payload: dict[str, object] = {"items": [1, 2]}
        config: dict[str, object] = {"limits": {"max": 10}}
        defaults: dict[str, object] = {"facts": {"tags": ["a"]}, "output": {}}
        memory = WorkingMemory(payload, config, defaults)

        payload["items"] = [99]
        config["limits"] = {"max": 0}
        defaults["facts"] = {"tags": ["z"]}

        read_items = memory.read("input.items")
        assert isinstance(read_items, list)
        read_items.append(999)

        snap = memory.snapshot()
        assert isinstance(snap["facts"], dict)
        snap["facts"]["tags"] = ["changed"]

        assert memory.read("input.items") == [1, 2]
        assert memory.read("config.limits.max") == 10
        assert memory.read("facts.tags") == ["a"]

    def test_read_only_view_exposes_only_read(self) -> None:
        """
        ReadOnlyMemoryView permits reading and does not expose write/delete hooks.
        """
        memory = WorkingMemory({"x": 5}, {})
        view = memory.as_read_only()

        assert view.read("input.x") == 5
        assert not hasattr(view, "_write")
        assert not hasattr(view, "_delete")

    def test_internal_write_and_delete_isolation(self) -> None:
        """
        Internal writes/deletes copy mutable values and keep input/config frozen.
        """
        memory = WorkingMemory({"a": 1}, {"b": 2})
        external_list = [1, 2]

        memory._write("facts.list", external_list)
        external_list.append(3)
        assert memory.read("facts.list") == [1, 2]

        memory._delete("facts.list")
        with pytest.raises(PathNotFoundError):
            memory.read("facts.list")

        with pytest.raises(ImmutableNamespaceError):
            memory._write("input.a", 99)
        with pytest.raises(ImmutableNamespaceError):
            memory._write("config.b", 99)

    def test_rejects_non_json_data_on_init_and_write(self) -> None:
        """
        Non-JSON Python objects fail fast during init and internal writes.
        """
        with pytest.raises(InputValidationError):
            WorkingMemory({"bad": {1, 2}}, {})  # type: ignore[dict-item]

        memory = WorkingMemory({}, {})
        with pytest.raises(SchemaValidationError):
            memory._write("facts.bad", object())  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("payload", "config", "defaults"),
        [
            ([], {}, None),
            ({}, [], None),
            ({}, {}, []),
            ({}, {}, {"facts": []}),
            ({}, {}, {"output": "bad"}),
        ],
    )
    def test_rejects_non_dict_namespaces_and_defaults(
        self,
        payload: object,
        config: object,
        defaults: object,
    ) -> None:
        """
        Non-dict payload, config, defaults, facts, or output raise InputValidationError.
        """
        with pytest.raises(InputValidationError):
            WorkingMemory(payload, config, defaults)  # type: ignore[arg-type]
