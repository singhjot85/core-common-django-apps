"""
Generic immutable-metadata registry for rules engine extensions.

Maps stable string identifiers to trusted Python implementations, enforces
JSON-compatible metadata with defensive copying, rejects duplicates and
unknown IDs, and supports permanent freezing after startup.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeVar

from core.libraries.rules_engine.core.exceptions import RuleValidationError
from core.libraries.rules_engine.core.schemas.json_validation import (
    validate_json_value,
)

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.types import JSONValue

T = TypeVar("T")


def _check_non_empty_str(value: object, field_name: str) -> None:
    """
    Require a non-empty string after stripping whitespace.
    """
    if not isinstance(value, str) or not value.strip():
        raise RuleValidationError(
            f"Metadata field '{field_name}' must be a non-empty string."
        )


def _copy_json_dict(value: object, field_name: str) -> dict[str, JSONValue]:
    """
    Validate a dict field as JSON-compatible and return an isolated deep copy.
    """
    if not isinstance(value, dict):
        raise RuleValidationError(
            f"Metadata field '{field_name}' must be a dictionary."
        )
    validate_json_value(value, path=f"/{field_name}", error_cls=RuleValidationError)
    return copy.deepcopy(value)


@dataclass(frozen=True)
class ComponentMetadata:
    """
    Immutable, JSON-serializable metadata describing a registered component.

    Nested dictionaries (``parameter_schema`` and ``capabilities``) are
    validated as JSON-compatible and defensively deep-copied on construction
    so callers cannot mutate stored metadata through shared references.

    Attributes:
        kind (str): Component category (for example, ``"function"``).
        id (str): Stable unique identifier within the registry.
        label (str): Human-readable display label.
        description (str): Plain-language summary of component behavior.
        parameter_schema (dict[str, JSONValue]): JSON-compatible parameter schema.
        capabilities (dict[str, JSONValue]): JSON-compatible capability flags.
    """

    kind: str
    id: str
    label: str
    description: str
    parameter_schema: dict[str, JSONValue]
    capabilities: dict[str, JSONValue]

    def __post_init__(self) -> None:
        """
        Validate required fields and deep-copy mutable metadata dictionaries.

        Raises:
            RuleValidationError:
            - ``kind``, ``id``, or ``label`` is empty or not a string.
            - ``description`` is not a string.
            - ``parameter_schema`` or ``capabilities`` is not a JSON-compatible dict.
        """
        _check_non_empty_str(self.kind, "kind")
        _check_non_empty_str(self.id, "id")
        _check_non_empty_str(self.label, "label")
        if not isinstance(self.description, str):
            raise RuleValidationError("Metadata field 'description' must be a string.")
        schema_copy = _copy_json_dict(self.parameter_schema, "parameter_schema")
        caps_copy = _copy_json_dict(self.capabilities, "capabilities")
        object.__setattr__(self, "parameter_schema", schema_copy)
        object.__setattr__(self, "capabilities", caps_copy)

    def clone(self) -> ComponentMetadata:
        """
        Return a fresh copy with isolated nested dictionaries.

        Returns:
            ComponentMetadata: Copy whose nested dicts do not alias ``self``.
        """
        return ComponentMetadata(
            kind=self.kind,
            id=self.id,
            label=self.label,
            description=self.description,
            parameter_schema=copy.deepcopy(self.parameter_schema),
            capabilities=copy.deepcopy(self.capabilities),
        )


class Registry(Generic[T]):
    """
    Registry mapping stable string names to trusted implementations.

    Supports startup registration followed by ``freeze()`` to prevent
    runtime mutation. Each test should create its own registry instance.
    """

    def __init__(self, *, kind: str | None = None) -> None:
        """
        Initialize an empty mutable registry.

        Args:
            kind (str | None, optional): Expected ``ComponentMetadata.kind``
                for registered entries. Defaults to None (any kind accepted).
        """
        self._kind = kind
        self._entries: dict[str, T] = {}
        self._metadata: dict[str, ComponentMetadata] = {}
        self._frozen = False

    @property
    def is_frozen(self) -> bool:
        """
        Return True once ``freeze()`` has been called.
        """
        return self._frozen

    def register(
        self,
        name: str,
        implementation: T,
        *,
        metadata: ComponentMetadata,
    ) -> None:
        """
        Register an implementation with validated, immutable metadata.

        Side effects:
        - Stores ``implementation`` and a cloned copy of ``metadata`` in memory.

        Args:
            name (str): Unique component identifier matching ``metadata.id``.
            implementation (T): Trusted Python implementation to register.
            metadata (ComponentMetadata): JSON-compatible metadata describing
                the component.

        Raises:
            RuleValidationError:
            - Registry is already frozen.
            - ``name`` is empty or does not match ``metadata.id``.
            - ``metadata.kind`` does not match the registry's ``kind``.
            - ``name`` is already registered.
        """
        self._validate_registration(name, metadata)
        self._entries[name] = implementation
        self._metadata[name] = metadata.clone()

    def _validate_registration(self, name: str, metadata: ComponentMetadata) -> None:
        """
        Enforce freeze state, name/metadata consistency, and uniqueness.
        """
        if self._frozen:
            raise RuleValidationError(f"Cannot register '{name}': registry is frozen.")
        _check_non_empty_str(name, "name")
        if name != metadata.id:
            raise RuleValidationError(
                f"Registration name '{name}' must match metadata.id '{metadata.id}'."
            )
        if self._kind is not None and metadata.kind != self._kind:
            raise RuleValidationError(
                f"Metadata kind '{metadata.kind}' does not match registry kind '{self._kind}'."
            )
        if name in self._entries:
            raise RuleValidationError(f"Component '{name}' is already registered.")

    def resolve(self, name: str) -> T:
        """
        Return the implementation registered under ``name``.

        Args:
            name (str): Registered component identifier.

        Returns:
            T: The registered implementation.

        Raises:
            RuleValidationError:
            - ``name`` is not registered.
        """
        if name not in self._entries:
            raise RuleValidationError(f"Unknown component '{name}'.")
        return self._entries[name]

    def describe(self) -> list[ComponentMetadata]:
        """
        Return cloned metadata for all registered components sorted by ID.

        Returns:
            list[ComponentMetadata]: Isolated metadata copies sorted by ``id``.
        """
        return [self._metadata[name].clone() for name in sorted(self._metadata)]

    def freeze(self) -> None:
        """
        Permanently prevent further registrations on this registry.

        Side effects:
        - Sets the registry to frozen state; subsequent ``register()`` calls raise.
        """
        self._frozen = True

    def __contains__(self, name: object) -> bool:
        """
        Return True if ``name`` is a registered component ID.

        Args:
            name (object): Candidate component identifier.

        Returns:
            bool: True when registered, False otherwise.
        """
        return name in self._entries
