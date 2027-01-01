"""
Registry bootstrap, coordinated freeze, and revision hashing for the rules engine.

Extends the pure-Python core registries with an idempotent Django startup
coordinator so custom host components may be registered before execution
freezes all five registries together and computes a deterministic revision hash.
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import TYPE_CHECKING, Any

from core.libraries.rules_engine.core.actions.builtins import (
    build_default_action_registry,
)
from core.libraries.rules_engine.core.conflicts.policies import (
    build_default_conflict_policy_registry,
)
from core.libraries.rules_engine.core.engine import RuleEngine
from core.libraries.rules_engine.core.inference.strategies import (
    build_default_inference_registry,
)
from core.libraries.rules_engine.core.registries.functions import (
    FunctionSpec,
    build_default_function_registry,
)
from core.libraries.rules_engine.core.transitions.policies import (
    build_default_transition_registry,
)
from core.libraries.rules_engine.exceptions import RuleRegistryError

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.actions.base import BaseAction
    from core.libraries.rules_engine.core.conflicts.base import BaseConflictPolicy
    from core.libraries.rules_engine.core.inference.base import BaseInferenceStrategy
    from core.libraries.rules_engine.core.registries.registry import (
        ComponentMetadata,
        Registry,
    )
    from core.libraries.rules_engine.core.transitions.base import BaseTransitionPolicy


def _registry_snapshot(registry: Registry[Any]) -> list[dict[str, Any]]:
    """
    Serialize registered component metadata for revision hashing and listing.
    """
    return [
        {
            "kind": meta.kind,
            "id": meta.id,
            "label": meta.label,
            "description": meta.description,
            "parameter_schema": meta.parameter_schema,
            "capabilities": meta.capabilities,
        }
        for meta in registry.describe()
    ]


class RegistryBundle:
    """
    Coordinated set of all five rules engine registries with atomic freeze.

    Once frozen, no registry accepts new entries and ``engine_revision`` stays
    fixed for the lifetime of the bundle.
    """

    def __init__(self) -> None:
        """
        Initialize mutable registries seeded with all pure-Python core defaults.
        """
        self._lock = threading.RLock()
        self.actions: Registry[BaseAction] = build_default_action_registry(freeze=False)
        self.inference: Registry[BaseInferenceStrategy] = (
            build_default_inference_registry(freeze=False)
        )
        self.transitions: Registry[BaseTransitionPolicy] = (
            build_default_transition_registry(freeze=False)
        )
        self.conflicts: Registry[BaseConflictPolicy] = (
            build_default_conflict_policy_registry(freeze=False)
        )
        self.functions: Registry[FunctionSpec] = build_default_function_registry(
            freeze=False
        )
        self._frozen = False
        self._revision: str | None = None
        self._engine: RuleEngine | None = None

    @property
    def frozen(self) -> bool:
        """
        Return True once ``freeze()`` has locked every registry in this bundle.
        """
        return self._frozen

    def _ensure_mutable(self, registry_name: str) -> None:
        """
        Guard registration calls against mutating a frozen bundle.
        """
        if self._frozen:
            raise RuleRegistryError(
                f"Cannot register into '{registry_name}' after rule registries are frozen."
            )

    def register_action(
        self,
        name: str,
        action: BaseAction,
        *,
        metadata: ComponentMetadata,
    ) -> None:
        """
        Register a custom action before registries freeze.
        """
        with self._lock:
            self._ensure_mutable("actions")
            self.actions.register(name, action, metadata=metadata)

    def register_inference_strategy(
        self,
        name: str,
        strategy: BaseInferenceStrategy,
        *,
        metadata: ComponentMetadata,
    ) -> None:
        """
        Register a custom inference strategy before registries freeze.
        """
        with self._lock:
            self._ensure_mutable("inference")
            self.inference.register(name, strategy, metadata=metadata)

    def register_transition_policy(
        self,
        name: str,
        policy: BaseTransitionPolicy,
        *,
        metadata: ComponentMetadata,
    ) -> None:
        """
        Register a custom transition policy before registries freeze.
        """
        with self._lock:
            self._ensure_mutable("transitions")
            self.transitions.register(name, policy, metadata=metadata)

    def register_conflict_policy(
        self,
        name: str,
        policy: BaseConflictPolicy,
        *,
        metadata: ComponentMetadata,
    ) -> None:
        """
        Register a custom conflict policy before registries freeze.
        """
        with self._lock:
            self._ensure_mutable("conflicts")
            self.conflicts.register(name, policy, metadata=metadata)

    def register_function(
        self,
        name: str,
        spec: FunctionSpec,
        *,
        metadata: ComponentMetadata,
    ) -> None:
        """
        Register a custom expression function before registries freeze.
        """
        with self._lock:
            self._ensure_mutable("functions")
            self.functions.register(name, spec, metadata=metadata)

    def freeze(self) -> str:
        """
        Freeze all five registries together and compute the revision hash.

        Idempotent: repeated calls return the cached revision without error.

        Returns:
            str: Deterministic SHA-256 hex digest of registered components.
        """
        with self._lock:
            if self._frozen and self._revision is not None:
                return self._revision
            self.actions.freeze()
            self.inference.freeze()
            self.transitions.freeze()
            self.conflicts.freeze()
            self.functions.freeze()
            self._frozen = True
            payload = self.list_components()
            canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
            self._revision = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            self._engine = RuleEngine(
                action_registry=self.actions,
                inference_registry=self.inference,
                transition_registry=self.transitions,
                conflict_registry=self.conflicts,
                function_registry=self.functions,
            )
            return self._revision

    def get_engine(self) -> RuleEngine:
        """
        Freeze registries if needed and return the shared thread-safe ``RuleEngine``.
        """
        with self._lock:
            if self._engine is None:
                self.freeze()
            assert self._engine is not None
            return self._engine

    def get_revision(self) -> str:
        """
        Freeze registries if needed and return the deterministic revision hash.
        """
        return self.freeze()

    def list_components(self) -> dict[str, list[dict[str, Any]]]:
        """
        Return sorted component metadata grouped by registry category.
        """
        return {
            "actions": _registry_snapshot(self.actions),
            "inference_strategies": _registry_snapshot(self.inference),
            "transition_policies": _registry_snapshot(self.transitions),
            "conflict_policies": _registry_snapshot(self.conflicts),
            "functions": _registry_snapshot(self.functions),
        }


_DEFAULT_LOCK = threading.Lock()
_DEFAULT_BUNDLE: RegistryBundle | None = None


def _get_bundle() -> RegistryBundle:
    """
    Return the process-wide ``RegistryBundle``, creating it on first access.
    """
    global _DEFAULT_BUNDLE
    if _DEFAULT_BUNDLE is not None:
        return _DEFAULT_BUNDLE
    with _DEFAULT_LOCK:
        if _DEFAULT_BUNDLE is None:
            _DEFAULT_BUNDLE = RegistryBundle()
        return _DEFAULT_BUNDLE


def bootstrap_default_registries() -> RegistryBundle:
    """
    Idempotently initialize the process-wide default registries.

    Called from ``RulesEngineConfig.ready()``. Safe to call multiple times.

    Returns:
        RegistryBundle: Active process-wide bundle.
    """
    return _get_bundle()


def register_action(
    name: str,
    action: BaseAction,
    *,
    metadata: ComponentMetadata,
) -> None:
    """
    Register a custom action in the default bundle before freeze.
    """
    _get_bundle().register_action(name, action, metadata=metadata)


def register_inference_strategy(
    name: str,
    strategy: BaseInferenceStrategy,
    *,
    metadata: ComponentMetadata,
) -> None:
    """
    Register a custom inference strategy in the default bundle before freeze.
    """
    _get_bundle().register_inference_strategy(name, strategy, metadata=metadata)


def register_transition_policy(
    name: str,
    policy: BaseTransitionPolicy,
    *,
    metadata: ComponentMetadata,
) -> None:
    """
    Register a custom transition policy in the default bundle before freeze.
    """
    _get_bundle().register_transition_policy(name, policy, metadata=metadata)


def register_conflict_policy(
    name: str,
    policy: BaseConflictPolicy,
    *,
    metadata: ComponentMetadata,
) -> None:
    """
    Register a custom conflict policy in the default bundle before freeze.
    """
    _get_bundle().register_conflict_policy(name, policy, metadata=metadata)


def register_function(
    name: str,
    spec: FunctionSpec,
    *,
    metadata: ComponentMetadata,
) -> None:
    """
    Register a custom expression function in the default bundle before freeze.
    """
    _get_bundle().register_function(name, spec, metadata=metadata)


def freeze_rule_registries() -> str:
    """
    Atomically freeze all default rule registries and return the revision hash.
    """
    return _get_bundle().freeze()


def is_frozen() -> bool:
    """
    Return True if the process-wide default registries are frozen.
    """
    return _get_bundle().frozen


def get_engine_revision() -> str:
    """
    Return the revision hash for the frozen process-wide rule registries.
    """
    return _get_bundle().get_revision()


def get_rule_engine() -> RuleEngine:
    """
    Return the shared thread-safe ``RuleEngine`` wired to frozen default registries.
    """
    return _get_bundle().get_engine()


def list_registered_components() -> dict[str, list[dict[str, Any]]]:
    """
    Return sorted metadata for every component registered in the default bundle.
    """
    return _get_bundle().list_components()
