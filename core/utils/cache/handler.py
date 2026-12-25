"""
Django ``BaseConnectionHandler`` wrapper for named process-local TTL caches.
"""

from django.utils.connection import BaseConnectionHandler

from core.utils.cache.thread_safe_ttl import ThreadSafeTTLCache


class LocalCacheHandler(BaseConnectionHandler):
    """
    Manage named ``ThreadSafeTTLCache`` instances using Django's connection handler pattern.

    Allows apps to obtain isolated in-memory LRU+TTL caches by alias (for
    example ``local_caches["security_keys"]``) configured via
    ``settings.LOCAL_CACHES``, falling back to ``max_size=128, ttl_seconds=300``
    when an alias is not explicitly declared.
    """

    settings_name = "LOCAL_CACHES"

    def create_connection(self, alias: str) -> ThreadSafeTTLCache:
        """
        Instantiate a ``ThreadSafeTTLCache`` for the requested cache ``alias``.

        Args:
            alias (str): Logical cache name (for example ``"security_keys"``).

        Returns:
            ThreadSafeTTLCache: Thread-safe bounded LRU+TTL cache instance.
        """
        config = self.settings.get(alias, {}) if isinstance(self.settings, dict) else {}
        return ThreadSafeTTLCache(
            max_size=config.get("MAX_SIZE", 128),
            ttl_seconds=config.get("TTL_SECONDS", 300),
        )


local_caches = LocalCacheHandler()

__all__ = [
    "LocalCacheHandler",
    "local_caches",
]
