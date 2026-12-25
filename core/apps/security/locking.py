"""
Deterministic PostgreSQL transaction-scoped advisory locks per schema.

PostgreSQL advisory locks are database-wide rather than schema-scoped, so the
64-bit signed lock ID is derived deterministically from ``(db_alias, schema)``
using SHA-256 (never Python's randomized ``hash()``).
"""

import hashlib
import typing
from contextlib import contextmanager

from django.db import connections, transaction

from core.apps.security.constants import ADVISORY_LOCK_NAMESPACE

if typing.TYPE_CHECKING:
    from collections.abc import Generator


def compute_advisory_lock_id(db_alias: str, schema_name: str) -> int:
    """
    Return a deterministic signed 64-bit integer lock ID for a schema domain.

    Uses SHA-256 over ``(ADVISORY_LOCK_NAMESPACE, db_alias, schema_name)`` so
    all worker processes and servers agree on the same PostgreSQL lock key.

    Args:
        db_alias (str): Django database connection alias (for example ``default``).
        schema_name (str): Active PostgreSQL schema name (for example ``public``).

    Returns:
        int: Signed 64-bit integer suitable for ``pg_advisory_xact_lock``.
    """
    material = f"{ADVISORY_LOCK_NAMESPACE}:{db_alias}:{schema_name}".encode()
    digest = hashlib.sha256(material).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


def get_schema_and_alias(using: str | None = None) -> tuple[str, str]:
    """
    Resolve the active ``(db_alias, schema_name)`` pair for key operations.

    Args:
        using (str, optional): Explicit database alias. Defaults to the
            current transaction connection alias.

    Returns:
        tuple[str, str]: ``(db_alias, schema_name)`` for the active connection.
    """
    db_alias = using or transaction.get_connection().alias
    conn = connections[db_alias]
    schema_name = str(conn.schema_name)
    return db_alias, schema_name


@contextmanager
def shared_key_lock(using: str | None = None) -> "Generator[int]":
    """
    Acquire a transaction-scoped shared advisory lock for encryption and reads.

    Opens a ``transaction.atomic`` block and runs ``pg_advisory_xact_lock_shared``
    on PostgreSQL. Multiple readers and savers proceed concurrently while
    blocking exclusive rotation and revocation transitions until commit.

    Constraints:
    - Never call ``exclusive_key_lock`` while holding this lock.

    Side effects:
    - Starts a database transaction (or savepoint if nested).
    - Holds a shared PostgreSQL advisory lock until transaction end.

    Args:
        using (str, optional): Database alias override. Defaults to active alias.

    Yields:
        int: The 64-bit advisory lock ID acquired for this schema.
    """
    with _advisory_xact_lock(using=using, exclusive=False) as lock_id:
        yield lock_id


@contextmanager
def exclusive_key_lock(using: str | None = None) -> "Generator[int]":
    """
    Acquire a transaction-scoped exclusive advisory lock for lifecycle transitions.

    Opens a ``transaction.atomic`` block and runs ``pg_advisory_xact_lock`` on
    PostgreSQL. Waits for active shared locks to finish and blocks new shared
    or exclusive key operations until the transaction commits or rolls back.

    Constraints:
    - Never call while holding ``shared_key_lock`` in the same transaction.

    Side effects:
    - Starts a database transaction (or savepoint if nested).
    - Holds an exclusive PostgreSQL advisory lock until transaction end.

    Args:
        using (str, optional): Database alias override. Defaults to active alias.

    Yields:
        int: The 64-bit advisory lock ID acquired for this schema.
    """
    with _advisory_xact_lock(using=using, exclusive=True) as lock_id:
        yield lock_id


@contextmanager
def _advisory_xact_lock(
    *,
    using: str | None,
    exclusive: bool,
) -> "Generator[int]":
    """
    Execute ``pg_advisory_xact_lock`` (or shared variant) inside ``transaction.atomic``.
    """
    db_alias, schema_name = get_schema_and_alias(using)
    lock_id = compute_advisory_lock_id(db_alias, schema_name)
    conn = connections[db_alias]
    fn_name = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"

    with transaction.atomic(using=db_alias):
        if conn.vendor == "postgresql":
            with conn.cursor() as cursor:
                cursor.execute(f"SELECT {fn_name}(%s)", [lock_id])
        yield lock_id
