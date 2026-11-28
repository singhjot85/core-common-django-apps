"""
Exceptions for app_resolver library.
"""


class AppResolverError(Exception):
    """Base exception for all app resolver errors."""


class AppBundleNotFoundError(AppResolverError):
    """Raised when an app bundle specification cannot be resolved."""


class AppDependencyCycleError(AppResolverError):
    """Raised when a circular dependency is detected during topological sorting."""
