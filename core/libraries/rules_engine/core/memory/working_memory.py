"""
Isolated per-invocation working memory with four namespaces.

Enforces copy-on-init, copy-on-read, copy-on-write, and copy-on-snapshot
isolation. Exposes ``ReadOnlyMemoryView`` for expression evaluation so
expressions can never mutate working memory.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import InputValidationError
from core.libraries.rules_engine.core.memory.paths import (
    apply_validated_delete,
    apply_validated_write,
    normalize_path,
    resolve_path,
)
from core.libraries.rules_engine.core.schemas.json_validation import (
    DEFAULT_JSON_LIMITS,
    JSONLimits,
    validate_json_value,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.core.types import JSONObject, JSONValue, Path


def _validate_object_namespace(
    value: object,
    namespace: str,
    limits: JSONLimits,
) -> JSONObject:
    """
    Require a namespace initializer to be a bounded JSON object and deep-copy it.
    """
    if not isinstance(value, dict):
        raise InputValidationError(
            f"Namespace '{namespace}' must be a JSON object.",
            code="invalid_namespace_type",
        )
    validate_json_value(
        value,
        limits=limits,
        path=f"/{namespace}",
        error_cls=InputValidationError,
    )
    return copy.deepcopy(value)


class ReadOnlyMemoryView:
    """
    Read-only facade exposing only ``read()`` to expression evaluation.
    """

    def __init__(self, memory: WorkingMemory) -> None:
        """
        Bind this view to a specific ``WorkingMemory`` instance.
        """
        self._memory = memory

    def read(self, path: Path | str) -> JSONValue:
        """
        Return an isolated deep copy of the value at ``path``.
        """
        return self._memory.read(path)


class WorkingMemory:
    """
    Per-invocation isolated storage holding ``input``, ``config``, ``facts``, and ``output``.

    ``input`` and ``config`` are immutable for the lifetime of the invocation.
    ``facts`` and ``output`` may be mutated only through internal ``_write`` and
    ``_delete`` methods used by Core Engine 2's mutation manager.
    """

    def __init__(
        self,
        payload: Mapping[str, JSONValue],
        config: Mapping[str, JSONValue],
        defaults: Mapping[str, JSONValue] | None = None,
        *,
        json_limits: JSONLimits = DEFAULT_JSON_LIMITS,
    ) -> None:
        """
        Validate and deep-copy all four namespaces into isolated storage.
        """
        self._json_limits = json_limits
        defaults_map: Mapping[str, JSONValue] = {} if defaults is None else defaults
        if not isinstance(defaults_map, dict):
            raise InputValidationError(
                "Defaults must be a JSON object.",
                code="invalid_defaults_type",
            )
        self._data: dict[str, JSONValue] = {
            "input": _validate_object_namespace(payload, "input", json_limits),
            "config": _validate_object_namespace(config, "config", json_limits),
            "facts": _validate_object_namespace(
                defaults_map.get("facts", {}), "facts", json_limits
            ),
            "output": _validate_object_namespace(
                defaults_map.get("output", {}), "output", json_limits
            ),
        }

    def read(self, path: Path | str) -> JSONValue:
        """
        Return an isolated deep copy of the value stored at ``path``.
        """
        normalized = normalize_path(path)
        return copy.deepcopy(resolve_path(self._data, normalized))

    def snapshot(self) -> dict[str, JSONValue]:
        """
        Return a deep copy of all four namespaces.
        """
        return copy.deepcopy(self._data)

    def as_read_only(self) -> ReadOnlyMemoryView:
        """
        Return a read-only facade suitable for expression evaluation.
        """
        return ReadOnlyMemoryView(self)

    def _write(self, path: Path | str, value: JSONValue) -> None:
        """
        Internal storage write used by Core Engine 2's mutation manager.

        Validates namespace mutability, JSON compatibility, and structural bounds
        before deep-copying ``value`` into storage.
        """
        normalized = normalize_path(path)
        validate_json_value(value, limits=self._json_limits)
        apply_validated_write(self._data, normalized, copy.deepcopy(value))

    def _delete(self, path: Path | str) -> None:
        """
        Internal storage delete used by Core Engine 2's mutation manager.
        """
        normalized = normalize_path(path)
        apply_validated_delete(self._data, normalized)
