"""
Register the built-in maintenance actions.
"""

from .fixture_management import FixtureManagementAction
from .flush_cache import FlushCacheAction
from .invalidate_cache import InvalidateCacheAction

__all__ = [
    "FixtureManagementAction",
    "FlushCacheAction",
    "InvalidateCacheAction",
]
