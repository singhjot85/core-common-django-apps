"""
URL resolution and route-building utilities.

Provides ``resolve_root_view`` for resolving ``ROOT_URL_PATH`` settings and
``resolve_and_build_paths`` for transforming declarative ``(file_path, api_path)``
URL mappings into Django URLResolver instances.
"""

from django.urls import URLResolver, include, path
from django.utils.module_loading import import_string


def resolve_root_view(root_url_path):
    """
    Resolve ``ROOT_URL_PATH`` setting into a Django view callable.

    Args:
        root_url_path (str | callable): Dotted import path or view callable/CBV.

    Returns:
        callable: Django view callable suitable for ``path("", ...)``.

    Raises:
        ImportError: If ``root_url_path`` is a dotted string that cannot be imported.
    """
    target = (
        import_string(root_url_path)
        if isinstance(root_url_path, str)
        else root_url_path
    )
    return target.as_view() if hasattr(target, "as_view") else target


def resolve_and_build_paths(url_mapping) -> list[URLResolver]:
    """
    Construct Django URLResolver patterns from an explicit ``(file_path, api_path)`` mapping.

    Normalizes slashes and ensures each included resolver ends with a trailing slash
    so sub-routes concatenate cleanly. App-level versioning (e.g. ``v1/``) is
    declared inside each app's own ``urls.py``.

    Args:
        url_mapping (Sequence[tuple[str, str]]): Sequence of ``(file_path, api_path)`` tuples.

    Returns:
        list[URLResolver]: List of Django URLResolver objects.

    Raises:
        ValueError: If any mapping entry is not a 2-tuple.
    """
    url_patterns: list[URLResolver] = []

    for entry in url_mapping:
        if len(entry) != 2:
            raise ValueError(f"Invalid URL mapping entry, got: {entry!r}")

        file_path, api_path = entry
        clean_path = api_path.strip("/")
        route = f"{clean_path}/" if clean_path else ""
        url_patterns.append(path(route, include(file_path)))

    return url_patterns
