"""
Thread-safe bounded process-local LRU cache for immutable ``CompiledRule`` plans.

Entries are keyed by ``(schema_name, rule_id, engine_revision, content_digest)``
so cross-tenant leakage and stale-plan reuse are impossible even inside one
worker process.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import TYPE_CHECKING

from core.libraries.rules_engine.runtime import get_rules_engine_settings

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.compiler import CompiledRule

CacheKey = tuple[str, str, str, str]


class CompiledRuleCache:
    """
    Bounded LRU cache storing concurrency-safe compiled workflow plans.

    Setting ``max_size=0`` disables storage while preserving hit/miss counters.
    """

    def __init__(self, max_size: int = 128) -> None:
        """
        Initialize the cache with an upper bound on retained entries.

        Args:
            max_size (int, optional): Maximum entries kept in memory. Must be
                zero or positive. Defaults to 128.

        Raises:
            ValueError: ``max_size`` is negative.
        """
        if max_size < 0:
            raise ValueError("COMPILED_CACHE_MAX_SIZE must be zero or positive.")
        self._max_size = max_size
        self._lock = threading.RLock()
        self._entries: OrderedDict[CacheKey, CompiledRule] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0

    def get(self, key: CacheKey) -> CompiledRule | None:
        """
        Look up a compiled plan and mark it most-recently-used on hit.

        Args:
            key (CacheKey): ``(schema_name, rule_id, engine_revision, content_digest)``.

        Returns:
            CompiledRule | None: Cached plan if present, otherwise None.
        """
        with self._lock:
            if key not in self._entries:
                self._misses += 1
                return None
            self._entries.move_to_end(key)
            self._hits += 1
            return self._entries[key]

    def put(self, key: CacheKey, compiled: CompiledRule) -> None:
        """
        Insert or refresh a compiled plan, evicting the oldest entry if full.

        Args:
            key (CacheKey): ``(schema_name, rule_id, engine_revision, content_digest)``.
            compiled (CompiledRule): Immutable compiled workflow plan.
        """
        if self._max_size == 0:
            return
        with self._lock:
            if key in self._entries:
                self._entries.move_to_end(key)
            self._entries[key] = compiled
            while len(self._entries) > self._max_size:
                self._entries.popitem(last=False)
                self._evictions += 1

    def invalidate_rule(self, schema_name: str, rule_id: str) -> int:
        """
        Remove all cached entries belonging to one rule inside one tenant schema.

        Args:
            schema_name (str): Tenant schema name.
            rule_id (str): String form of the rule UUID.

        Returns:
            int: Number of removed cache entries.
        """
        with self._lock:
            victims = [
                key
                for key in self._entries
                if key[0] == schema_name and key[1] == rule_id
            ]
            for key in victims:
                del self._entries[key]
            return len(victims)

    def invalidate_schema(self, schema_name: str) -> int:
        """
        Remove all cached entries belonging to one tenant schema.

        Args:
            schema_name (str): Tenant schema name.

        Returns:
            int: Number of removed cache entries.
        """
        with self._lock:
            victims = [key for key in self._entries if key[0] == schema_name]
            for key in victims:
                del self._entries[key]
            return len(victims)

    def clear(self) -> None:
        """
        Evict every entry and leave counters intact.
        """
        with self._lock:
            self._entries.clear()

    def stats(self) -> dict[str, int]:
        """
        Return a snapshot of cache size and hit/miss/eviction counters.

        Returns:
            dict[str, int]: Dictionary with ``size``, ``max_size``, ``hits``,
                ``misses``, and ``evictions``.
        """
        with self._lock:
            return {
                "size": len(self._entries),
                "max_size": self._max_size,
                "hits": self._hits,
                "misses": self._misses,
                "evictions": self._evictions,
            }


_CACHE_LOCK = threading.Lock()
_DEFAULT_CACHE: CompiledRuleCache | None = None


def get_compiled_rule_cache() -> CompiledRuleCache:
    """
    Return the lazily initialized process-wide ``CompiledRuleCache``.

    Sized from ``RulesEngineSettings.COMPILED_CACHE_MAX_SIZE`` on first access.

    Returns:
        CompiledRuleCache: Process-wide thread-safe LRU cache.
    """
    global _DEFAULT_CACHE
    if _DEFAULT_CACHE is not None:
        return _DEFAULT_CACHE
    with _CACHE_LOCK:
        if _DEFAULT_CACHE is None:
            max_size = get_rules_engine_settings().COMPILED_CACHE_MAX_SIZE
            _DEFAULT_CACHE = CompiledRuleCache(max_size=max_size)
        return _DEFAULT_CACHE
