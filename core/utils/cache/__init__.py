"""
Shared process-local LRU+TTL caching utilities and named cache handler.
"""

from core.utils.cache.handler import LocalCacheHandler, local_caches
from core.utils.cache.thread_safe_ttl import ThreadSafeTTLCache

__all__ = [
    "LocalCacheHandler",
    "ThreadSafeTTLCache",
    "local_caches",
]
