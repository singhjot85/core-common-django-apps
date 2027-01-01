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

        Args:
            memory (WorkingMemory): Backing working memory to read from.
        """
        self._memory = memory

    def read(self, path: Path | str) -> JSONValue:
        """
        Return an isolated deep copy of the value at ``path``.

        Args:
            path (Path | str): Token tuple or string path to read.

        Returns:
            JSONValue: Deep copy of the stored value.

        Raises:
            PathNotFoundError: Key or index does not exist.
            PathResolutionError: Path syntax is invalid or traverses a non-container.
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

        Args:
            payload (Mapping[str, JSONValue]): Read-only ``input`` JSON object.
            config (Mapping[str, JSONValue]): Read-only ``config`` JSON object.
            defaults (Mapping[str, JSONValue] | None, optional): Optional object
                containing ``facts`` and/or ``output`` initial dicts. Defaults to None.
            json_limits (JSONLimits, optional): Bounds enforced on init and
                subsequent ``_write()`` calls. Defaults to ``DEFAULT_JSON_LIMITS``.

        Raises:
            InputValidationError:
            - ``defaults``, ``payload``, ``config``, ``facts``, or ``output`` is
              not a JSON object or fails JSON compatibility validation.
            ExecutionLimitExceeded:
            - Any namespace exceeds ``json_limits``.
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

        Args:
            path (Path | str): Token tuple or string path to read.

        Returns:
            JSONValue: Deep copy of the stored value.

        Raises:
            PathNotFoundError: Key or index does not exist.
            PathResolutionError: Path syntax is invalid or traverses a non-container.
        """
        normalized = normalize_path(path)
        return copy.deepcopy(resolve_path(self._data, normalized))

    def snapshot(self) -> dict[str, JSONValue]:
        """
        Return a deep copy of all four namespaces.

        Returns:
            dict[str, JSONValue]: Isolated mapping with ``input``, ``config``,
                ``facts``, and ``output`` copies.
        """
        return copy.deepcopy(self._data)

    def as_read_only(self) -> ReadOnlyMemoryView:
        """
        Return a read-only facade suitable for expression evaluation.

        Returns:
            ReadOnlyMemoryView: View exposing only ``read()``.
        """
        return ReadOnlyMemoryView(self)

    def _write(self, path: Path | str, value: JSONValue) -> None:
        """
        Internal storage write used by Core Engine 2's mutation manager.

        Validates namespace mutability, JSON compatibility, and structural bounds
        before deep-copying ``value`` into storage.

        Side effects:
        - Mutates ``facts`` or ``output`` in place.

        Args:
            path (Path | str): Target path in a mutable namespace.
            value (JSONValue): New JSON-compatible value to store.

        Raises:
            ImmutableNamespaceError: Target namespace is ``input`` or ``config``.
            SchemaValidationError: ``value`` fails JSON compatibility checks.
            ExecutionLimitExceeded: ``value`` exceeds ``json_limits``.
            PathNotFoundError: Parent does not exist or list index is out of range.
            PathResolutionError: Path is invalid or root replacement is not a dict.
        """
        normalized = normalize_path(path)
        validate_json_value(value, limits=self._json_limits)
        apply_validated_write(self._data, normalized, copy.deepcopy(value))

    def _delete(self, path: Path | str) -> None:
        """
        Internal storage delete used by Core Engine 2's mutation manager.

        Side effects:
        - Deletes the target entry from ``facts`` or ``output`` in place.

        Args:
            path (Path | str): Target path in a mutable namespace.

        Raises:
            ImmutableNamespaceError: Target namespace is ``input`` or ``config``.
            PathNotFoundError: Parent, key, or list index does not exist.
            PathResolutionError: Path is invalid or targets a namespace root.
        """
        normalized = normalize_path(path)
        apply_validated_delete(self._data, normalized)
