"""
Security key cache built on top of ``core.utils.cache.ThreadSafeTTLCache``.

Entries are keyed by ``(db_alias, schema_name, key_id)`` so tenant schemas
never share cached key material inside the same worker process.
"""

from core.utils.cache import ThreadSafeTTLCache

CacheKey = tuple[str, str, str]


class KeyCache(ThreadSafeTTLCache[CacheKey, bytes]):
    """
    Process-local bounded LRU+TTL cache specialized for unwrapped DEK bytes.

    Inherits thread safety, TTL expiration, LRU eviction, and per-key
    single-flight loading from ``core.utils.cache.ThreadSafeTTLCache``.
    """

    def invalidate_schema(self, db_alias: str, schema_name: str) -> None:
        """
        Remove every cached DEK entry belonging to ``(db_alias, schema_name)``.

        Args:
            db_alias (str): Django database connection alias.
            schema_name (str): PostgreSQL schema name to evict.
        """
        self.invalidate_prefix((db_alias, schema_name))


__all__ = [
    "CacheKey",
    "KeyCache",
]
