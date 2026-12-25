"""
Security domain wrapper around ``core.utils.database.locking.advisory_lock``.

Registers the security key lifecycle namespace in ``advisory_lock_registry`` and
exposes ``shared_key_lock`` / ``exclusive_key_lock`` helpers scoped per schema.
"""

import typing
from contextlib import contextmanager

from core.apps.security.constants import ADVISORY_LOCK_NAMESPACE
from core.utils.database.helpers import get_schema_and_alias
from core.utils.database.locking import (
    advisory_lock,
    advisory_lock_registry,
    to_lock_int32,
)

if typing.TYPE_CHECKING:
    from collections.abc import Generator

SECURITY_KEY_LOCK_OWNER = "core.apps.security"

advisory_lock_registry.contribute(
    (ADVISORY_LOCK_NAMESPACE, "key-lifecycle"),
    owner=SECURITY_KEY_LOCK_OWNER,
)


def compute_advisory_lock_id(db_alias: str, schema_name: str) -> tuple[int, int]:
    """
    Return the deterministic ``(namespace_id, resource_id)`` pair for a schema.

    Args:
        db_alias (str): Django database connection alias.
        schema_name (str): Active PostgreSQL schema name.

    Returns:
        tuple[int, int]: Signed 32-bit ``(namespace_id, resource_id)`` tuple
            passed to ``pg_advisory_xact_lock(%s, %s)``.
    """
    namespace_id = to_lock_int32(ADVISORY_LOCK_NAMESPACE)
    resource_id = to_lock_int32(f"{db_alias}:{schema_name}")
    return namespace_id, resource_id


@contextmanager
def shared_key_lock(using: str | None = None) -> "Generator[tuple[int, int]]":
    """
    Acquire a transaction-scoped shared advisory lock for encryption and reads.

    Delegates to ``core.utils.database.locking.advisory_lock(..., shared=True)``,
    which opens a ``transaction.atomic`` block and runs
    ``pg_advisory_xact_lock_shared(namespace_id, resource_id)``.

    Constraints:
    - Never call ``exclusive_key_lock`` while holding this lock.

    Args:
        using (str, optional): Database alias override. Defaults to active alias.

    Yields:
        tuple[int, int]: ``(namespace_id, resource_id)`` acquired for this schema.
    """
    db_alias, schema_name = get_schema_and_alias(using)
    with advisory_lock(
        ADVISORY_LOCK_NAMESPACE,
        f"{db_alias}:{schema_name}",
        shared=True,
        using=db_alias,
    ) as lock_pair:
        yield lock_pair


@contextmanager
def exclusive_key_lock(using: str | None = None) -> "Generator[tuple[int, int]]":
    """
    Acquire a transaction-scoped exclusive advisory lock for lifecycle transitions.

    Delegates to ``core.utils.database.locking.advisory_lock(..., shared=False)``,
    which opens a ``transaction.atomic`` block and runs
    ``pg_advisory_xact_lock(namespace_id, resource_id)``.

    Constraints:
    - Never call while holding ``shared_key_lock`` in the same transaction.

    Args:
        using (str, optional): Database alias override. Defaults to active alias.

    Yields:
        tuple[int, int]: ``(namespace_id, resource_id)`` acquired for this schema.
    """
    db_alias, schema_name = get_schema_and_alias(using)
    with advisory_lock(
        ADVISORY_LOCK_NAMESPACE,
        f"{db_alias}:{schema_name}",
        shared=False,
        using=db_alias,
    ) as lock_pair:
        yield lock_pair


__all__ = [
    "compute_advisory_lock_id",
    "exclusive_key_lock",
    "get_schema_and_alias",
    "shared_key_lock",
]
