"""
Register the built-in maintenance actions.
"""

from .flush_cache import FlushCacheAction
from .invalidate_cache import InvalidateCacheAction

__all__ = [
    "FlushCacheAction",
    "InvalidateCacheAction",
]
