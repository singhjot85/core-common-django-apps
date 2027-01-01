"""
Unit tests for path parsing, normalization, resolution, writes, and deletes.
"""

from __future__ import annotations

import pytest

from core.libraries.rules_engine.core.exceptions import (
    ImmutableNamespaceError,
    PathNotFoundError,
    PathResolutionError,
)
from core.libraries.rules_engine.core.memory import (
    apply_validated_delete,
    apply_validated_write,
    normalize_path,
    parse_path,
    resolve_path,
)


class TestPathParsing:
    """
    Verify valid and malformed memory path grammar handling.
    """

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("input", ("input",)),
            ("input.order.amount", ("input", "order", "amount")),
            ("input.items[0].price", ("input", "items", 0, "price")),
            ('facts["key.with.dot"]', ("facts", "key.with.dot")),
            ("facts['a[0]']", ("facts", "a[0]")),
            ('output["0"]', ("output", "0")),
            ('output["escaped\\"quote"]', ("output", 'escaped"quote')),
            ("facts['escaped\\'quote']", ("facts", "escaped'quote")),
            ('facts["back\\\\slash"]', ("facts", "back\\slash")),
        ],
    )
    def test_parse_valid_paths(self, raw: str, expected: tuple[object, ...]) -> None:
        """
        Valid namespace, dot, bracket key, escape, and index paths parse to tokens.
        """
        assert parse_path(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "unknown.field",
            "input.",
            "input..a",
            "input.items[-1]",
            "input.items[0:2]",
            "input.items[*]",
            "input.items[01]",
            "input['']",
            'input["unterminated]',
            'input["bad\\nescape"]',
            "input[",
            "input['a'x",
            "input[0x",
            "input[a]",
            "input.a b",
            "123.a",
        ],
    )
    def test_parse_malformed_paths_rejected(self, raw: str) -> None:
        """
        Invalid syntax, escapes, negative indices, slices, and unknown roots raise.
        """
        with pytest.raises(PathResolutionError):
            parse_path(raw)

    def test_normalize_accepts_string_and_rejects_invalid_segments(self) -> None:
        """
        Normalization parses strings and rejects empty, bool, negative, or bad segments.
        """
        assert normalize_path("facts.items[0]") == ("facts", "items", 0)

        for bad in (
            (),
            ("facts", True),
            ("facts", -1),
            ("other", "x"),
            ("facts", 1.5),
            ("facts", {"k": "v"}),
        ):
            with pytest.raises(PathResolutionError):
                normalize_path(bad)  # type: ignore[arg-type]


class TestPathMutations:
    """
    Verify resolution, write rules, and delete rules across namespaces.
    """

    def test_resolve_and_missing_key(self) -> None:
        """
        Resolving finds nested values and raises on missing keys or wrong containers.
        """
        data: dict[str, object] = {
            "input": {"items": [{"price": 9}], "count": 5},
            "config": {},
            "facts": {},
            "output": {},
        }

        assert resolve_path(data, parse_path("input.items[0].price")) == 9  # type: ignore[arg-type]
        with pytest.raises(PathNotFoundError):
            resolve_path(data, parse_path("input.items[2].price"))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            resolve_path(data, parse_path("input.items.price"))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            resolve_path(data, ("input", 0))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            resolve_path(data, ("input", "items", True))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            resolve_path(data, ("input", "count", "child"))  # type: ignore[arg-type]

    def test_write_mutable_rules_and_root_replacement(self) -> None:
        """
        Writes allow new keys, existing list replacement, and dict root replacement.
        """
        data = {
            "input": {},
            "config": {},
            "facts": {"items": [1, 2]},
            "output": {},
        }

        apply_validated_write(data, ("facts", "added"), "ok")
        apply_validated_write(data, ("facts", "items", 1), 99)
        apply_validated_write(data, ("output",), {"done": True})

        assert data["facts"] == {"items": [1, 99], "added": "ok"}
        assert data["output"] == {"done": True}

    def test_write_rejects_immutable_missing_parent_and_bad_targets(self) -> None:
        """
        Writes block input/config, missing parents, bad indices, and scalar targets.
        """
        data: dict[str, object] = {
            "input": {},
            "config": {},
            "facts": {"items": [1], "scalar": 42},
            "output": {},
        }

        with pytest.raises(ImmutableNamespaceError):
            apply_validated_write(data, ("input", "x"), 1)  # type: ignore[arg-type]
        with pytest.raises(ImmutableNamespaceError):
            apply_validated_write(data, ("config", "x"), 1)  # type: ignore[arg-type]
        with pytest.raises(PathNotFoundError):
            apply_validated_write(data, ("facts", "missing", "child"), 1)  # type: ignore[arg-type]
        with pytest.raises(PathNotFoundError):
            apply_validated_write(data, ("facts", "items", 1), 2)  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_write(data, ("facts",), [1, 2])  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_write(data, ("facts", 0), 1)  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_write(data, ("facts", "items", "x"), 1)  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_write(data, ("facts", "scalar", "x"), 1)  # type: ignore[arg-type]

    def test_delete_rules(self) -> None:
        """
        Delete removes existing mutable items and blocks roots, missing, or bad types.
        """
        data: dict[str, object] = {
            "input": {"a": 1},
            "config": {"b": 2},
            "facts": {"x": 1, "items": [10, 20], "scalar": 7},
            "output": {},
        }

        apply_validated_delete(data, ("facts", "x"))  # type: ignore[arg-type]
        apply_validated_delete(data, ("facts", "items", 0))  # type: ignore[arg-type]
        assert data["facts"] == {"items": [20], "scalar": 7}

        with pytest.raises(ImmutableNamespaceError):
            apply_validated_delete(data, ("input", "a"))  # type: ignore[arg-type]
        with pytest.raises(ImmutableNamespaceError):
            apply_validated_delete(data, ("config", "b"))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_delete(data, ("facts",))  # type: ignore[arg-type]
        with pytest.raises(PathNotFoundError):
            apply_validated_delete(data, ("facts", "missing"))  # type: ignore[arg-type]
        with pytest.raises(PathNotFoundError):
            apply_validated_delete(data, ("facts", "items", 5))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_delete(data, ("facts", 0))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_delete(data, ("facts", "items", False))  # type: ignore[arg-type]
        with pytest.raises(PathResolutionError):
            apply_validated_delete(data, ("facts", "scalar", "x"))  # type: ignore[arg-type]
