"""
Path parser, normalizer, resolver, and validated storage mutation helpers.

Uses typed token tuples (e.g. ``("input", "items", 0, "price")``) as the
canonical representation across working memory reads, writes, and Core 2
conflict overlap detection.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from core.libraries.rules_engine.core.exceptions import (
    ImmutableNamespaceError,
    PathNotFoundError,
    PathResolutionError,
)

if TYPE_CHECKING:
    from core.libraries.rules_engine.core.types import JSONValue, Path, PathSegment

NAMESPACES: frozenset[str] = frozenset({"input", "config", "facts", "output"})
READ_ONLY_NAMESPACES: frozenset[str] = frozenset({"input", "config"})
MUTABLE_NAMESPACES: frozenset[str] = frozenset({"facts", "output"})

_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_INDEX_RE = re.compile(r"0|[1-9][0-9]*")


def _read_quoted_key(raw: str, pos: int) -> tuple[str, int]:
    """
    Parse a single- or double-quoted string key starting at ``pos``.
    """
    quote = raw[pos]
    pos += 1
    chars: list[str] = []
    while pos < len(raw):
        ch = raw[pos]
        if ch == "\\" and pos + 1 < len(raw):
            nxt = raw[pos + 1]
            if nxt in (quote, "\\"):
                chars.append(nxt)
                pos += 2
                continue
            raise PathResolutionError(f"Invalid escape sequence in path '{raw}'.")
        if ch == quote:
            return "".join(chars), pos + 1
        chars.append(ch)
        pos += 1
    raise PathResolutionError(f"Unterminated string key in path '{raw}'.")


def _read_bracket_segment(raw: str, pos: int) -> tuple[PathSegment, int]:
    """
    Parse a bracketed segment (quoted string key or non-negative integer index).
    """
    pos += 1  # consume '['
    if pos >= len(raw):
        raise PathResolutionError(f"Unterminated bracket in path '{raw}'.")
    if raw[pos] in ('"', "'"):
        key, pos = _read_quoted_key(raw, pos)
        if not key:
            raise PathResolutionError(f"Empty bracket key in path '{raw}'.")
        if pos >= len(raw) or raw[pos] != "]":
            raise PathResolutionError(f"Expected ']' in path '{raw}'.")
        return key, pos + 1
    match = _INDEX_RE.match(raw, pos)
    if match is None:
        raise PathResolutionError(f"Invalid bracket segment in path '{raw}'.")
    end = match.end()
    if end >= len(raw) or raw[end] != "]":
        raise PathResolutionError(f"Expected ']' after index in path '{raw}'.")
    return int(match.group(0)), end + 1


def _read_dot_segment(raw: str, pos: int) -> tuple[str, int]:
    """
    Parse a dot-prefixed identifier segment.
    """
    pos += 1  # consume '.'
    match = _IDENT_RE.match(raw, pos)
    if match is None:
        raise PathResolutionError(f"Invalid identifier after '.' in path '{raw}'.")
    return match.group(0), match.end()


def parse_path(raw: str) -> Path:
    """
    Parse a string memory path into a canonical tuple of string/int tokens.

    Grammar: a known namespace (``input``, ``config``, ``facts``, or ``output``)
    followed by zero or more ``.ident``, ``[nonneg_int]``, ``["key"]``, or
    ``['key']`` segments. Leading zeros on multi-digit indices are rejected.

    Args:
        raw (str): Dot/bracket path expression to parse.

    Returns:
        Path: Tuple of tokens starting with the namespace string.

    Raises:
        PathResolutionError:
        - Input is empty or not a string.
        - Root namespace is invalid or unknown.
        - Syntax contains negative indices, slices, wildcards, invalid escapes,
          empty bracket keys, or unexpected trailing characters.
    """
    if not isinstance(raw, str) or not raw:
        raise PathResolutionError("Path must be a non-empty string.")
    match = _IDENT_RE.match(raw, 0)
    if match is None:
        raise PathResolutionError(f"Invalid root namespace in path '{raw}'.")
    namespace = match.group(0)
    if namespace not in NAMESPACES:
        raise PathResolutionError(f"Unknown namespace '{namespace}'.")
    segments: list[PathSegment] = [namespace]
    pos = match.end()
    while pos < len(raw):
        ch = raw[pos]
        if ch == ".":
            segment, pos = _read_dot_segment(raw, pos)
        elif ch == "[":
            segment, pos = _read_bracket_segment(raw, pos)
        else:
            raise PathResolutionError(f"Unexpected character '{ch}' in path '{raw}'.")
        segments.append(segment)
    return tuple(segments)


def normalize_path(path: Path | str) -> Path:
    """
    Validate a token tuple or parse a string into a canonical ``Path``.

    Args:
        path (Path | str): String path or pre-parsed token tuple.

    Returns:
        Path: Validated canonical token tuple.

    Raises:
        PathResolutionError:
        - Input is neither a non-empty tuple nor a valid path string.
        - Root namespace is unknown.
        - Any segment is a ``bool``, negative integer, or unsupported type.
    """
    if isinstance(path, str):
        return parse_path(path)
    if not isinstance(path, tuple) or not path:
        raise PathResolutionError("Path must be a non-empty tuple or string.")
    root = path[0]
    if not isinstance(root, str) or root not in NAMESPACES:
        raise PathResolutionError(f"Unknown namespace '{root}'.")
    for segment in path[1:]:
        if isinstance(segment, bool):
            raise PathResolutionError("Boolean values are not valid path segments.")
        if isinstance(segment, int):
            if segment < 0:
                raise PathResolutionError("Negative list indices are not allowed.")
            continue
        if isinstance(segment, str):
            continue
        raise PathResolutionError(
            f"Unsupported path segment type '{type(segment).__name__}'."
        )
    return path


def _step_container(
    container: JSONValue,
    segment: PathSegment,
    full_path: Path,
) -> JSONValue:
    """
    Advance one segment through a dict or list container.
    """
    if isinstance(container, dict):
        if not isinstance(segment, str):
            raise PathResolutionError(
                f"Object segment in path {full_path!r} must be a string."
            )
        if segment not in container:
            raise PathNotFoundError(f"Key '{segment}' not found in path {full_path!r}.")
        return container[segment]
    if isinstance(container, list):
        if isinstance(segment, bool) or not isinstance(segment, int):
            raise PathResolutionError(
                f"Array segment in path {full_path!r} must be a non-negative integer."
            )
        if segment < 0 or segment >= len(container):
            raise PathNotFoundError(
                f"Index {segment} out of range in path {full_path!r}."
            )
        return container[segment]
    raise PathResolutionError(
        f"Cannot traverse '{type(container).__name__}' in path {full_path!r}."
    )


def resolve_path(data: dict[str, JSONValue], path: Path) -> JSONValue:
    """
    Resolve ``path`` inside ``data`` and return the referenced value.

    Caller is responsible for copying mutable values before returning them
    across isolation boundaries.

    Args:
        data (dict[str, JSONValue]): Namespace storage mapping.
        path (Path): Canonical token tuple to traverse.

    Returns:
        JSONValue: Direct reference to the value stored at ``path``.

    Raises:
        PathNotFoundError:
        - A dictionary key does not exist or a list index is out of range.
        PathResolutionError:
        - A segment type mismatches its container or traverses a scalar.
    """
    current: JSONValue = data
    for segment in path:
        current = _step_container(current, segment, path)
    return current


def _require_mutable_namespace(path: Path) -> str:
    """
    Ensure the path targets a mutable namespace (``facts`` or ``output``).
    """
    namespace = path[0]
    if not isinstance(namespace, str) or namespace in READ_ONLY_NAMESPACES:
        raise ImmutableNamespaceError(
            f"Namespace '{namespace}' is read-only and cannot be mutated."
        )
    if namespace not in MUTABLE_NAMESPACES:
        raise PathResolutionError(f"Unknown namespace '{namespace}'.")
    return namespace


def apply_validated_write(
    data: dict[str, JSONValue],
    path: Path,
    value: JSONValue,
) -> None:
    """
    Write ``value`` into a mutable namespace at ``path`` without auto-creating parents.

    New keys may be added to an existing dict, existing list indices may be
    replaced (no implicit append), and root replacement requires a dict.

    Side effects:
    - Mutates ``data`` in place at ``path``.

    Args:
        data (dict[str, JSONValue]): Namespace storage mapping to mutate.
        path (Path): Canonical target path in ``facts`` or ``output``.
        value (JSONValue): Validated JSON value (already isolated by caller).

    Raises:
        ImmutableNamespaceError:
        - Target namespace is ``input`` or ``config``.
        PathNotFoundError:
        - Parent container does not exist or list index is out of range.
        PathResolutionError:
        - Root replacement is not a dict, namespace is unknown, or leaf type
          mismatches the parent container.
    """
    namespace = _require_mutable_namespace(path)
    if len(path) == 1:
        if not isinstance(value, dict):
            raise PathResolutionError(
                f"Replacing root namespace '{namespace}' requires a JSON object."
            )
        data[namespace] = value
        return
    parent = resolve_path(data, path[:-1])
    leaf = path[-1]
    if isinstance(parent, dict):
        if not isinstance(leaf, str):
            raise PathResolutionError(f"Object key in path {path!r} must be a string.")
        parent[leaf] = value
        return
    if isinstance(parent, list):
        if isinstance(leaf, bool) or not isinstance(leaf, int):
            raise PathResolutionError(
                f"Array index in path {path!r} must be a non-negative integer."
            )
        if leaf < 0 or leaf >= len(parent):
            raise PathNotFoundError(f"Index {leaf} out of range in path {path!r}.")
        parent[leaf] = value
        return
    raise PathResolutionError(
        f"Cannot write into '{type(parent).__name__}' at path {path!r}."
    )


def apply_validated_delete(data: dict[str, JSONValue], path: Path) -> None:
    """
    Delete an existing key or list element from a mutable namespace at ``path``.

    Side effects:
    - Removes the target entry from ``data`` in place.

    Args:
        data (dict[str, JSONValue]): Namespace storage mapping to mutate.
        path (Path): Canonical target path in ``facts`` or ``output``.

    Raises:
        ImmutableNamespaceError:
        - Target namespace is ``input`` or ``config``.
        PathResolutionError:
        - Path targets a namespace root, namespace is unknown, or leaf type
          mismatches the parent container.
        PathNotFoundError:
        - Parent container, key, or list index does not exist.
    """
    namespace = _require_mutable_namespace(path)
    if len(path) == 1:
        raise PathResolutionError(f"Cannot delete root namespace '{namespace}'.")
    parent = resolve_path(data, path[:-1])
    leaf = path[-1]
    if isinstance(parent, dict):
        if not isinstance(leaf, str):
            raise PathResolutionError(f"Object key in path {path!r} must be a string.")
        if leaf not in parent:
            raise PathNotFoundError(f"Key '{leaf}' not found in path {path!r}.")
        del parent[leaf]
        return
    if isinstance(parent, list):
        if isinstance(leaf, bool) or not isinstance(leaf, int):
            raise PathResolutionError(
                f"Array index in path {path!r} must be a non-negative integer."
            )
        if leaf < 0 or leaf >= len(parent):
            raise PathNotFoundError(f"Index {leaf} out of range in path {path!r}.")
        del parent[leaf]
        return
    raise PathResolutionError(
        f"Cannot delete from '{type(parent).__name__}' at path {path!r}."
    )
