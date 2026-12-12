"""
Check that cache maintenance stays inside the active tenant namespace.
"""

from django.core.cache import cache
from django_tenants.cache import make_key, reverse_key


def supports_scoped_cache_actions() -> bool:
    """
    Return whether the cache exposes tenant-aware pattern operations.
    """
    client = getattr(cache, "client", None)
    return (
        cache.key_func is make_key
        and getattr(client, "reverse_key", None) is reverse_key
        and callable(getattr(cache, "iter_keys", None))
        and callable(getattr(cache, "delete_pattern", None))
    )
