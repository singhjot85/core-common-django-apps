"""
Unit tests for generic Registry, ComponentMetadata, and built-in functions.
"""

from __future__ import annotations

import json
import math

import pytest

from core.libraries.rules_engine.core.exceptions import (
    ExpressionEvaluationError,
    RuleValidationError,
)
from core.libraries.rules_engine.core.registries import (
    ComponentMetadata,
    Registry,
    build_default_function_registry,
)


def _sample_metadata(
    comp_id: str = "demo",
    *,
    kind: str = "function",
) -> ComponentMetadata:
    """
    Build valid ComponentMetadata for registry tests.
    """
    return ComponentMetadata(
        kind=kind,
        id=comp_id,
        label="Demo",
        description="Demo component",
        parameter_schema={"type": "array", "nested": {"k": "v"}},
        capabilities={"pure": True},
    )


class TestRegistry:
    """
    Verify registration, collision detection, immutability, and freezing.
    """

    def test_register_resolve_and_describe(self) -> None:
        """
        Registered components resolve by ID and emit JSON-serializable metadata.
        """
        reg: Registry[int] = Registry(kind="function")
        meta = _sample_metadata("alpha")

        reg.register("alpha", 42, metadata=meta)

        assert "alpha" in reg
        assert reg.resolve("alpha") == 42
        described = reg.describe()
        assert len(described) == 1
        assert json.dumps(described[0].parameter_schema)
        assert json.dumps(described[0].capabilities)

    def test_duplicate_registration_rejected(self) -> None:
        """
        Registering the same component ID twice raises RuleValidationError.
        """
        reg: Registry[int] = Registry()
        reg.register("dup", 1, metadata=_sample_metadata("dup"))

        with pytest.raises(RuleValidationError, match="already registered"):
            reg.register("dup", 2, metadata=_sample_metadata("dup"))

    def test_unknown_component_raises(self) -> None:
        """
        Resolving an unregistered ID raises RuleValidationError.
        """
        reg: Registry[int] = Registry()

        with pytest.raises(RuleValidationError, match="Unknown component"):
            reg.resolve("missing")

    def test_freeze_blocks_further_registration(self) -> None:
        """
        Calling freeze() prevents any subsequent register() calls.
        """
        reg: Registry[int] = Registry()
        reg.freeze()

        assert reg.is_frozen is True
        with pytest.raises(RuleValidationError, match="frozen"):
            reg.register("late", 1, metadata=_sample_metadata("late"))

    def test_metadata_mutation_is_isolated(self) -> None:
        """
        Mutating input dicts or describe() results cannot alter stored metadata.
        """
        schema: dict[str, object] = {"type": "array", "extra": ["a"]}
        caps: dict[str, object] = {"pure": True}
        meta = ComponentMetadata(
            kind="function",
            id="iso",
            label="Iso",
            description="Isolation test",
            parameter_schema=schema,
            capabilities=caps,
        )
        reg: Registry[int] = Registry()
        reg.register("iso", 1, metadata=meta)

        schema["extra"] = ["mutated"]
        caps["pure"] = False
        returned = reg.describe()[0]
        returned.capabilities["pure"] = False

        fresh = reg.describe()[0]
        assert fresh.parameter_schema["extra"] == ["a"]
        assert fresh.capabilities["pure"] is True

    def test_mismatched_name_and_kind_rejected(self) -> None:
        """
        Registration rejects empty name, mismatched name/id, or wrong registry kind.
        """
        reg: Registry[int] = Registry(kind="action")

        with pytest.raises(RuleValidationError, match="non-empty string"):
            reg.register("  ", 1, metadata=_sample_metadata("a", kind="action"))
        with pytest.raises(RuleValidationError, match="must match metadata.id"):
            reg.register("a", 1, metadata=_sample_metadata("b", kind="action"))
        with pytest.raises(RuleValidationError, match="does not match registry kind"):
            reg.register("a", 1, metadata=_sample_metadata("a", kind="function"))

    def test_non_json_metadata_rejected(self) -> None:
        """
        Callables and non-finite floats inside metadata raise with JSON Pointer paths.
        """
        with pytest.raises(
            RuleValidationError, match="Unsupported non-JSON value"
        ) as exc_callable:
            ComponentMetadata(
                kind="function",
                id="bad",
                label="Bad",
                description="Callable in metadata",
                parameter_schema={},
                capabilities={"fn": lambda x: x},
            )
        assert exc_callable.value.issues[0].path == "/capabilities/fn"

        with pytest.raises(
            RuleValidationError, match="Float values must be finite"
        ) as exc_nan:
            ComponentMetadata(
                kind="function",
                id="nan",
                label="NaN",
                description="Non-finite float",
                parameter_schema={"limit": math.nan},
                capabilities={},
            )
        assert exc_nan.value.issues[0].path == "/parameter_schema/limit"

    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"kind": "   "}, "kind"),
            ({"id": ""}, "id"),
            ({"label": "  "}, "label"),
            ({"description": 123}, "description"),
            ({"parameter_schema": []}, "dictionary"),
            ({"capabilities": "bad"}, "dictionary"),
            ({"parameter_schema": {1: "bad"}}, "strings"),
        ],
    )
    def test_metadata_field_validation_edge_cases(
        self,
        kwargs: dict[str, object],
        match: str,
    ) -> None:
        """
        Invalid ComponentMetadata fields raise RuleValidationError consistently.
        """
        base: dict[str, object] = {
            "kind": "function",
            "id": "ok",
            "label": "OK",
            "description": "Valid description",
            "parameter_schema": {},
            "capabilities": {},
        }
        base.update(kwargs)

        with pytest.raises(RuleValidationError, match=match):
            ComponentMetadata(**base)  # type: ignore[arg-type]


class TestBuiltinFunctions:
    """
    Verify built-in pure function behavior and strict argument validation.
    """

    def test_default_registry_is_frozen_and_complete(self) -> None:
        """
        Default function registry ships frozen with the expected v1 functions.
        """
        reg = build_default_function_registry()
        expected = {
            "abs",
            "between",
            "coalesce",
            "contains",
            "len",
            "max",
            "min",
            "sum",
        }

        assert reg.is_frozen is True
        assert {item.id for item in reg.describe()} == expected

    @pytest.mark.parametrize(
        ("name", "args", "expected"),
        [
            ("len", [[1, 2, 3]], 3),
            ("len", ["abc"], 3),
            ("len", [{"a": 1}], 1),
            ("sum", [[1, 2, 3.5]], 6.5),
            ("sum", [[]], 0),
            ("min", [[5, 2, 9]], 2),
            ("max", [[5, 2, 9]], 9),
            ("abs", [-7], 7),
            ("abs", [0], 0),
            ("between", [10, 10, 20], True),
            ("between", [21, 10, 20], False),
            ("contains", [["a", "b"], "a"], True),
            ("contains", ["hello", "ell"], True),
            ("contains", [{"x": 1}, "x"], True),
            ("coalesce", ["first", "second"], "first"),
            ("coalesce", [None, None, "ok", "later"], "ok"),
            ("coalesce", [None, None], None),
        ],
    )
    def test_builtin_function_results(
        self,
        name: str,
        args: list[object],
        expected: object,
    ) -> None:
        """
        Built-in functions return expected JSON values on valid inputs.
        """
        reg = build_default_function_registry()
        spec = reg.resolve(name)

        assert spec.invoke(name, args) == expected

    @pytest.mark.parametrize(
        ("name", "args"),
        [
            ("len", [123]),
            ("sum", ["not-a-list"]),
            ("sum", [[1, True]]),
            ("sum", [[1e308, 1e308]]),
            ("abs", [False]),
            ("min", [[]]),
            ("min", [123]),
            ("max", [[]]),
            ("max", ["bad"]),
            ("between", [True, 0, 10]),
            ("contains", [123, 1]),
            ("contains", ["hello", 1]),
            ("contains", [{"a": 1}, 1]),
            ("abs", [1, 2]),
        ],
    )
    def test_builtin_rejects_invalid_arguments(
        self,
        name: str,
        args: list[object],
    ) -> None:
        """
        Built-ins reject bool numbers, wrong container types, overflows, and bad arity.
        """
        reg = build_default_function_registry()

        with pytest.raises(ExpressionEvaluationError):
            reg.resolve(name).invoke(name, args)
