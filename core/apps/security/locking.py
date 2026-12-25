"""
Deterministic PostgreSQL transaction-scoped advisory locks per schema.

PostgreSQL advisory locks are database-wide rather than schema-scoped, so the
64-bit signed lock ID is derived deterministically from ``(db_alias, schema)``
using SHA-256.
"""

import hashlib
import typing
from contextlib import contextmanager

from django.db import connections, transaction

if typing.TYPE_CHECKING:
    from collections.abc import Iterator

_LOCK_NAMESPACE = "core.apps.security:key-lifecycle"


def compute_advisory_lock_id(db_alias: str, schema_name: str) -> int:
    """
    Return a deterministic signed 64-bit integer lock ID for ``(db_alias, schema_name)``.
    """
    material = f"{_LOCK_NAMESPACE}:{db_alias}:{schema_name}".encode()
    digest = hashlib.sha256(material).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


def get_schema_and_alias(using: str | None = None) -> tuple[str, str]:
    """
    Return ``(db_alias, schema_name)`` for the given database alias.
    """
    db_alias = using or transaction.get_connection().alias
    conn = connections[db_alias]
    schema_name = str(conn.schema_name)
    return db_alias, schema_name


@contextmanager
def shared_key_lock(using: str | None = None) -> "Iterator[int]":
    """
    Acquire a transaction-scoped shared advisory lock for encryption/save paths.

    Multiple readers/savers proceed concurrently while blocking exclusive
    rotation and revocation transitions.
    """
    with _advisory_xact_lock(using=using, exclusive=False) as lock_id:
        yield lock_id


@contextmanager
def exclusive_key_lock(using: str | None = None) -> "Iterator[int]":
    """
    Acquire a transaction-scoped exclusive advisory lock for lifecycle transitions.

    Must never be called while holding a shared lock in the same transaction.
    """
    with _advisory_xact_lock(using=using, exclusive=True) as lock_id:
        yield lock_id


@contextmanager
def _advisory_xact_lock(
    *,
    using: str | None,
    exclusive: bool,
) -> "Iterator[int]":
    """
    Run ``pg_advisory_xact_lock`` (or shared variant) inside an atomic block.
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
