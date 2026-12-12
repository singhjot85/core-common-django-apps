"""
Register the built-in cache maintenance actions.
"""

from .flush_cache import FlushCacheAction
from .invalidate_cache import InvalidateCacheAction

__all__ = ["FlushCacheAction", "InvalidateCacheAction"]
