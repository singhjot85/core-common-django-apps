"""
Unit tests for strict JSON validation and Draft 2020-12 JSONSchemaValidator.
"""

from __future__ import annotations

import math

import pytest

from core.libraries.rules_engine.core.exceptions import (
    ExecutionLimitExceeded,
    InputValidationError,
    OutputValidationError,
    SchemaValidationError,
)
from core.libraries.rules_engine.core.schemas import (
    JSONLimits,
    JSONSchemaValidator,
    SchemaLimits,
    escape_json_pointer,
    is_finite_number,
    join_json_pointer,
    validate_json_value,
)


class TestJSONValidation:
    """
    Verify JSON type strictness, finiteness, pointer helpers, and structural bounds.
    """

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (0, True),
            (42, True),
            (3.14, True),
            (True, False),
            (False, False),
            (math.nan, False),
            (math.inf, False),
            (-math.inf, False),
            ("123", False),
            (None, False),
        ],
    )
    def test_is_finite_number(self, value: object, expected: bool) -> None:
        """
        Finite numeric check accepts int/finite float and rejects bool/NaN/Inf/other.
        """
        assert is_finite_number(value) is expected

    def test_json_pointer_escaping_and_joining(self) -> None:
        """
        RFC 6901 pointer helpers escape '~' as '~0' and '/' as '~1'.
        """
        assert escape_json_pointer("a/b~c") == "a~1b~0c"
        assert join_json_pointer("", "a/b~c") == "/a~1b~0c"
        assert join_json_pointer("/root", 0) == "/root/0"

    @pytest.mark.parametrize(
        "value",
        [
            {"bad": math.nan},
            {"bad": math.inf},
            {"bad": -math.inf},
            {"bad": {1, 2}},
            {"bad": (1, 2)},
            {123: "non-string key"},
        ],
    )
    def test_rejects_non_json_and_non_finite_values(self, value: object) -> None:
        """
        Non-JSON types, non-string keys, and non-finite floats raise validation errors.
        """
        with pytest.raises(SchemaValidationError):
            validate_json_value(value)

    def test_enforces_depth_nodes_string_and_collection_limits(self) -> None:
        """
        JSONLimits raise ExecutionLimitExceeded when any structural bound is crossed.
        """
        with pytest.raises(ExecutionLimitExceeded):
            validate_json_value([[[1]]], limits=JSONLimits(max_depth=2))
        with pytest.raises(ExecutionLimitExceeded):
            validate_json_value([1, 2, 3], limits=JSONLimits(max_nodes=3))
        with pytest.raises(ExecutionLimitExceeded):
            validate_json_value("abcdef", limits=JSONLimits(max_string_length=4))
        with pytest.raises(ExecutionLimitExceeded):
            validate_json_value([1, 2, 3], limits=JSONLimits(max_collection_size=2))
        with pytest.raises(ExecutionLimitExceeded):
            validate_json_value(
                {"a": 1, "b": 2, "c": 3}, limits=JSONLimits(max_collection_size=2)
            )
        with pytest.raises(ExecutionLimitExceeded):
            validate_json_value(1 << 40, limits=JSONLimits(max_int_bits=32))


class TestJSONSchemaValidator:
    """
    Verify schema compilation, local-only refs, diagnostics, and non-mutation.
    """

    def test_validates_nested_schema_and_reports_pointer_paths(self) -> None:
        """
        Invalid instances raise with JSON Pointer paths and no raw sensitive values.
        """
        validator = JSONSchemaValidator()
        compiled = validator.compile(
            {
                "type": "object",
                "required": ["amount", "customer"],
                "properties": {
                    "amount": {"type": "number", "minimum": 0},
                    "customer": {
                        "type": "object",
                        "properties": {"email": {"type": "string"}},
                        "required": ["email"],
                    },
                },
            }
        )

        validator.validate(
            compiled,
            {"amount": 10, "customer": {"email": "a@example.com"}},
        )

        with pytest.raises(InputValidationError) as exc_info:
            validator.validate(
                compiled,
                {"amount": -5, "customer": {}},
                error_cls=InputValidationError,
            )

        paths = {issue.path for issue in exc_info.value.issues}
        assert "/amount" in paths
        assert "/customer" in paths

    def test_escapes_tilde_and_slash_keys_in_error_paths(self) -> None:
        """
        Schema validation error paths escape '~' and '/' per RFC 6901 JSON Pointer.
        """
        validator = JSONSchemaValidator()
        compiled = validator.compile(
            {
                "type": "object",
                "properties": {"a/b~c": {"type": "integer"}},
            }
        )

        with pytest.raises(SchemaValidationError) as exc_info:
            validator.validate(compiled, {"a/b~c": "wrong"}, path="/payload")

        assert exc_info.value.issues[0].path == "/payload/a~1b~0c"

    def test_root_level_error_has_empty_pointer_path(self) -> None:
        """
        Root-level schema failure without base_path reports an empty JSON Pointer.
        """
        validator = JSONSchemaValidator()
        compiled = validator.compile({"type": "object"})

        with pytest.raises(SchemaValidationError) as exc_info:
            validator.validate(compiled, "not-an-object")

        assert exc_info.value.issues[0].path == ""

    def test_does_not_materialize_defaults_or_mutate_instance(self) -> None:
        """
        JSON Schema default annotations are never injected into the validated instance.
        """
        validator = JSONSchemaValidator()
        compiled = validator.compile(
            {
                "type": "object",
                "properties": {
                    "status": {"type": "string", "default": "active"},
                },
            }
        )
        instance: dict[str, object] = {}

        validator.validate(compiled, instance, error_cls=OutputValidationError)

        assert instance == {}

    def test_supports_local_ref_and_rejects_remote_ref(self) -> None:
        """
        Local '#' fragment refs compile while external URIs and non-str refs fail.
        """
        validator = JSONSchemaValidator()
        local = validator.compile(
            {
                "$defs": {"code": {"type": "string", "minLength": 2}},
                "type": "object",
                "properties": {"code": {"$ref": "#/$defs/code"}},
            }
        )
        validator.validate(local, {"code": "OK"})

        for bad_schema in (
            {"properties": {"x": {"$ref": "https://example.com/schema.json"}}},
            {"allOf": [{"$dynamicRef": "https://example.com/dyn.json"}]},
            {"properties": {"x": {"$ref": 123}}},
        ):
            with pytest.raises(SchemaValidationError, match="local fragment"):
                validator.compile(bad_schema)  # type: ignore[arg-type]

    def test_rejects_non_dict_invalid_and_oversized_schema(self) -> None:
        """
        Non-dict, malformed Draft 2020-12, and oversized schemas fail at compile time.
        """
        validator = JSONSchemaValidator(schema_limits=SchemaLimits(max_nodes=4))

        with pytest.raises(SchemaValidationError):
            validator.compile("not-a-dict")  # type: ignore[arg-type]
        with pytest.raises(SchemaValidationError):
            validator.compile({"type": "not-a-type"})
        with pytest.raises(ExecutionLimitExceeded):
            validator.compile(
                {
                    "type": "object",
                    "properties": {"a": {"type": "string"}, "b": {"type": "number"}},
                }
            )
