"""
Generic thread-safe bounded process-local LRU+TTL cache with single-flight loading.

Suitable for caching expensive or sensitive in-memory objects (such as unwrapped
DEKs) that should not be persisted in a distributed cache like Valkey.
"""

import threading
import time
import typing
from collections import OrderedDict
from dataclasses import dataclass
from typing import Generic, TypeVar

if typing.TYPE_CHECKING:
    from collections.abc import Callable

K = TypeVar("K")
V = TypeVar("V")


@dataclass(frozen=True)
class _CacheEntry(Generic[V]):
    """
    Immutable cache record pairing a cached value with its monotonic expiry time.
    """

    value: V
    expires_at: float


class ThreadSafeTTLCache(Generic[K, V]):
    """
    Thread-safe bounded LRU+TTL in-memory cache with per-key single-flight loading.

    Prevents cache-stampede calls on concurrent misses for the same key by
    serializing loader execution per key while leaving unrelated keys unlocked.

    Attributes:
        max_size (int): Maximum number of entries retained in memory.
        ttl_seconds (int): Default time-to-live for stored entries, in seconds.
    """

    def __init__(self, *, max_size: int = 128, ttl_seconds: int = 300) -> None:
        """
        Initialize an empty cache with the given capacity and default TTL.

        Args:
            max_size (int, optional): Maximum retained entries. Defaults to 128.
            ttl_seconds (int, optional): Default TTL in seconds. Defaults to 300.
        """
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._entries: OrderedDict[K, _CacheEntry[V]] = OrderedDict()
        self._inflight: dict[K, threading.Lock] = {}

    def get(self, key: K) -> V | None:
        """
        Return the cached value if present and unexpired, otherwise ``None``.

        Side effects:
        - Marks the entry as most-recently-used on hit.
        - Removes the entry immediately if expired.

        Args:
            key (K): Hashable cache key.

        Returns:
            V | None: Cached value or ``None`` on miss/expiry.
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
        self,
        key: K,
        value: V,
        *,
        ttl_seconds: int | None = None,
    ) -> None:
        """
        Store a value in the cache, evicting the least recently used entry if full.

        No-op when ``max_size <= 0`` or the effective TTL is ``<= 0``.

        Args:
            key (K): Hashable cache key.
            value (V): Value to cache.
            ttl_seconds (int, optional): Override TTL in seconds. Defaults to
                ``self.ttl_seconds``.
        """
        effective_ttl = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        if effective_ttl <= 0 or self.max_size <= 0:
            return

        expires_at = time.monotonic() + effective_ttl

        with self._lock:
            self._entries[key] = _CacheEntry(value=value, expires_at=expires_at)
            self._entries.move_to_end(key)

            while len(self._entries) > self.max_size:
                self._entries.popitem(last=False)

    def get_or_load(
        self,
        key: K,
        loader: "Callable[[], V]",
        *,
        ttl_seconds: int | None = None,
    ) -> V:
        """
        Return a cached value or execute ``loader`` once per concurrent miss.

        Args:
            key (K): Hashable cache key.
            loader (Callable[[], V]): Zero-argument callable invoked on cache miss.
            ttl_seconds (int, optional): Override TTL for the loaded entry.

        Returns:
            V: Cached or freshly loaded value.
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

    def invalidate(self, key: K) -> None:
        """
        Remove a single key entry from the cache.

        Args:
            key (K): Cache key to evict.
        """
        with self._lock:
            self._entries.pop(key, None)

    def invalidate_prefix(self, prefix: tuple[typing.Any, ...]) -> None:
        """
        Remove every tuple-keyed entry whose leading elements match ``prefix``.

        Args:
            prefix (tuple): Leading tuple elements to match against stored keys.
        """
        prefix_len = len(prefix)

        with self._lock:
            stale = [
                cache_key
                for cache_key in self._entries
                if isinstance(cache_key, tuple) and cache_key[:prefix_len] == prefix
            ]
            for cache_key in stale:
                self._entries.pop(cache_key, None)

    def clear(self) -> None:
        """
        Remove all entries from the cache.
        """
        with self._lock:
            self._entries.clear()

    def _acquire_flight_lock(self, key: K) -> threading.Lock:
        """
        Get or create the per-key single-flight lock and acquire it.
        """
        with self._lock:
            flight_lock = self._inflight.setdefault(key, threading.Lock())
        flight_lock.acquire()
        return flight_lock

    def _release_flight_lock(self, key: K, flight_lock: threading.Lock) -> None:
        """
        Release the per-key single-flight lock and remove it if uncontended.
        """
        flight_lock.release()
        with self._lock:
            if self._inflight.get(key) is flight_lock and not flight_lock.locked():
                self._inflight.pop(key, None)
