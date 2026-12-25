"""
Bounded process-local TTL cache for unwrapped DEKs with single-flight loading.

Entries are keyed by ``(db_alias, schema_name, key_id)`` so tenant schemas
never share cached key material inside the same worker process.
"""

import threading
import time
import typing
from collections import OrderedDict
from dataclasses import dataclass

if typing.TYPE_CHECKING:
    from collections.abc import Callable

CacheKey = tuple[str, str, str]


@dataclass(frozen=True)
class _CacheEntry:
    """
    Immutable cache record pairing unwrapped DEK bytes with an expiry timestamp.
    """

    value: bytes
    expires_at: float


class KeyCache:
    """
    Thread-safe bounded LRU+TTL cache with per-key single-flight loading.
    """

    def __init__(self, *, max_size: int = 128, ttl_seconds: int = 300) -> None:
        """
        Initialize an empty cache with the given capacity and TTL.
        """
        self._max_size = max_size
        self._ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._entries: OrderedDict[CacheKey, _CacheEntry] = OrderedDict()
        self._inflight: dict[CacheKey, threading.Lock] = {}

    def get(self, key: CacheKey) -> bytes | None:
        """
        Return the cached DEK if present and unexpired, otherwise ``None``.
        """
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= time.monotonic():
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return entry.value

    def set(
        self, key: CacheKey, value: bytes, *, ttl_seconds: int | None = None
    ) -> None:
        """
        Store a DEK in the cache, evicting the least recently used entry if full.
        """
        effective_ttl = self._ttl_seconds if ttl_seconds is None else ttl_seconds
        if effective_ttl <= 0 or self._max_size <= 0:
            return
        expires_at = time.monotonic() + effective_ttl
        with self._lock:
            self._entries[key] = _CacheEntry(value=value, expires_at=expires_at)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_size:
                self._entries.popitem(last=False)

    def get_or_load(
        self,
        key: CacheKey,
        loader: "Callable[[], bytes]",
        *,
        ttl_seconds: int | None = None,
    ) -> bytes:
        """
        Return a cached DEK or load it once per concurrent cache miss.
        """
        cached = self.get(key)
        if cached is not None:
            return cached
        flight_lock = self._acquire_flight_lock(key)
        try:
            cached = self.get(key)
            if cached is not None:
                return cached
            value = loader()
            self.set(key, value, ttl_seconds=ttl_seconds)
            return value
        finally:
            self._release_flight_lock(key, flight_lock)

    def invalidate(self, key: CacheKey) -> None:
        """
        Remove a single key entry from the cache.
        """
        with self._lock:
            self._entries.pop(key, None)

    def invalidate_schema(self, db_alias: str, schema_name: str) -> None:
        """
        Remove every cached entry belonging to ``(db_alias, schema_name)``.
        """
        with self._lock:
            stale = [
                cache_key
                for cache_key in self._entries
                if cache_key[0] == db_alias and cache_key[1] == schema_name
            ]
            for cache_key in stale:
                self._entries.pop(cache_key, None)

    def clear(self) -> None:
        """
        Remove all entries from the cache.
        """
        with self._lock:
            self._entries.clear()

    def _acquire_flight_lock(self, key: CacheKey) -> threading.Lock:
        """
        Get or create the per-key single-flight lock and acquire it.
        """
        with self._lock:
            flight_lock = self._inflight.setdefault(key, threading.Lock())
        flight_lock.acquire()
        return flight_lock

    def _release_flight_lock(self, key: CacheKey, flight_lock: threading.Lock) -> None:
        """
        Release the per-key single-flight lock and clean it up if uncontended.
        """
        flight_lock.release()
        with self._lock:
            if self._inflight.get(key) is flight_lock and not flight_lock.locked():
                self._inflight.pop(key, None)
