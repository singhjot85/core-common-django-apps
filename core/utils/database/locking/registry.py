"""
Lazy registry for unique PostgreSQL advisory lock ``(namespace, resource_id)`` pairs.

Apps across the project can contribute advisory lock definitions via
``advisory_lock_registry.contribute(...)`` so lock keys never collide silently.
"""

from django.utils.functional import empty

from core.exceptions import RegistryException
from core.libraries.swappable_settings.lazy_objects.base import BaseLazyRegistry


class LazyAdvisoryLockRegistry(BaseLazyRegistry):
    """
    Lazy singleton registry enforcing unique ``(namespace, resource_id)`` lock keys.

    Stores a mapping of ``(namespace, resource_id) -> owner_label`` and raises
    ``RegistryException`` if two different owners claim the same pair.
    """

    container_class: type = dict

    def contribute(
        self,
        source: tuple[str | int, str | int] | dict[tuple[str | int, str | int], str],
        *,
        owner: str = "",
        **kwargs,
    ) -> None:
        """
        Register one or more unique ``(namespace, resource_id)`` advisory lock keys.

        Re-registering the exact same pair with the exact same ``owner`` is
        idempotent so repeated app imports do not fail.

        Args:
            source (tuple | dict): Either a single ``(namespace, resource_id)``
                pair or a mapping of ``(namespace, resource_id) -> owner``.
            owner (str, optional): Logical owner name when ``source`` is a tuple
                (for example ``"core.apps.security"``). Defaults to ``""``.

        Raises:
            RegistryException: When a ``(namespace, resource_id)`` pair is
                already registered by a different owner.
            ValueError: When ``source`` is not a 2-tuple or dict of 2-tuples.
        """
        del kwargs

        if self._wrapped is empty:
            self._setup()

        if isinstance(source, dict):
            entries = source.items()
        elif isinstance(source, tuple) and len(source) == 2:
            entries = [(source, owner)]
        else:
            raise ValueError(
                "advisory_lock_registry.contribute() expects a "
                "(namespace, resource_id) tuple or a dict mapping pairs to owner."
            )

        for key_pair, pair_owner in entries:
            if not isinstance(key_pair, tuple) or len(key_pair) != 2:
                raise ValueError(
                    f"Invalid advisory lock key {key_pair!r}; expected (namespace, resource_id)."
                )

            existing_owner = self._wrapped.get(key_pair)
            if existing_owner is not None and existing_owner != pair_owner:
                raise RegistryException(
                    f"Advisory lock {key_pair!r} is already registered by "
                    f"'{existing_owner}' (cannot re-register for '{pair_owner}')."
                )

            self._wrapped[key_pair] = pair_owner

    def is_registered(
        self,
        namespace: str | int,
        resource_id: str | int,
    ) -> bool:
        """
        Return True if ``(namespace, resource_id)`` has been registered.
        """
        if self._wrapped is empty:
            self._setup()
        return (namespace, resource_id) in self._wrapped


advisory_lock_registry = LazyAdvisoryLockRegistry()

__all__ = [
    "LazyAdvisoryLockRegistry",
    "advisory_lock_registry",
]
