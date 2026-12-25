"""
Generic PostgreSQL transaction-scoped advisory locking utility.

Uses PostgreSQL's two-argument advisory lock functions
``pg_advisory_xact_lock(namespace, resource_id)`` and
``pg_advisory_xact_lock_shared(namespace, resource_id)`` so locks are grouped
cleanly by namespace and automatically released on commit or rollback.
"""

import hashlib
import typing
from contextlib import contextmanager

from django.db import connections, transaction

from core.utils.database.helpers import get_schema_and_alias

if typing.TYPE_CHECKING:
    from collections.abc import Generator

_INT32_MIN = -(2**31)
_INT32_MAX = 2**31 - 1


def to_lock_int32(value: int | str) -> int:
    """
    Convert an integer or string lock key component to a signed 32-bit integer.

    Strings are hashed deterministically with SHA-256 (never Python's
    randomized ``hash()``) so every worker process derives the same key.

    Args:
        value (int | str): Namespace or resource identifier.

    Returns:
        int: Signed 32-bit integer valid for PostgreSQL two-argument advisory locks.

    Raises:
        ValueError: When an integer falls outside signed 32-bit bounds.
    """
    if isinstance(value, int) and not isinstance(value, bool):
        if value < _INT32_MIN or value > _INT32_MAX:
            raise ValueError(
                f"Advisory lock key {value} must fit in signed 32-bit range "
                f"[{_INT32_MIN}, {_INT32_MAX}]."
            )
        return value

    digest = hashlib.sha256(str(value).encode("utf-8")).digest()
    return int.from_bytes(digest[:4], byteorder="big", signed=True)


@contextmanager
def advisory_lock(
    namespace: int | str,
    resource_id: int | str,
    *,
    shared: bool = False,
    using: str | None = None,
) -> "Generator[tuple[int, int]]":
    """
    Acquire a transaction-scoped PostgreSQL two-argument advisory lock.

    Opens a ``transaction.atomic`` block (or savepoint when nested) and runs
    ``SELECT pg_advisory_xact_lock(%s, %s)`` (or ``pg_advisory_xact_lock_shared``
    when ``shared=True``) on PostgreSQL connections. The lock is released
    automatically when the transaction commits or rolls back.

    Side effects:
    - Starts a database transaction on ``using`` (or the active alias).
    - Holds a shared or exclusive PostgreSQL advisory lock until transaction end.

    Args:
        namespace (int | str): Logical lock group identifier (32-bit int or
            string hashed via SHA-256).
        resource_id (int | str): Specific resource key within ``namespace``
            (32-bit int or string hashed via SHA-256).
        shared (bool, optional): Acquire a shared lock when True, allowing
            concurrent shared holders while blocking exclusive locks.
            Defaults to False.
        using (str, optional): Django database alias override. Defaults to the
            active transaction connection alias.

    Yields:
        tuple[int, int]: ``(namespace_id, resource_id_int)`` passed to PostgreSQL.
    """
    db_alias, _ = get_schema_and_alias(using)
    conn = connections[db_alias]

    namespace_id = to_lock_int32(namespace)
    resource_id_int = to_lock_int32(resource_id)

    lock_function = (
        "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
    )

    with transaction.atomic(using=db_alias):
        if conn.vendor == "postgresql":
            with conn.cursor() as cursor:
                cursor.execute(
                    f"SELECT {lock_function}(%s, %s)",
                    [namespace_id, resource_id_int],
                )
        yield namespace_id, resource_id_int
