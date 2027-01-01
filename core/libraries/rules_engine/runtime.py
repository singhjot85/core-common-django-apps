"""
Lazy runtime helpers for the Django rules engine integration.

Provides thread-safe settings access, tenant schema validation, canonical
identifier/version parsing, deterministic content digests, payload byte caps,
and optimistic-concurrency revision tokens.
"""

from __future__ import annotations

import hashlib
import json
import threading
from typing import TYPE_CHECKING, Any

from django.db import connection

from core.libraries.rules_engine.app_settings import RulesEngineSettings
from core.libraries.rules_engine.exceptions import (
    RulePayloadLimitError,
    RuleTenantContextError,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from core.libraries.rules_engine.models_abstract import AbstractRuleEngineRules

_SETTINGS_LOCK = threading.Lock()
_SETTINGS_INSTANCE: RulesEngineSettings | None = None


def get_rules_engine_settings() -> RulesEngineSettings:
    """
    Return the lazily initialized ``RulesEngineSettings`` singleton.

    Thread-safe. Reads defaults and ``settings.RULES_ENGINE_SETTINGS``.

    Returns:
        RulesEngineSettings: Active settings container instance.
    """
    global _SETTINGS_INSTANCE
    if _SETTINGS_INSTANCE is not None:
        return _SETTINGS_INSTANCE
    with _SETTINGS_LOCK:
        if _SETTINGS_INSTANCE is None:
            _SETTINGS_INSTANCE = RulesEngineSettings()
        return _SETTINGS_INSTANCE


def get_current_schema_name() -> str:
    """
    Return the active PostgreSQL tenant schema name for the current connection.

    Never falls back to the ``public`` schema.

    Returns:
        str: Non-empty tenant schema name.

    Raises:
        RuleTenantContextError:
        - Connection has no ``schema_name`` or it is empty.
        - Active schema is ``public``.
    """
    schema_name = getattr(connection, "schema_name", None)
    if not isinstance(schema_name, str) or not schema_name.strip():
        raise RuleTenantContextError(
            "No active tenant schema context is set for rule access."
        )
    normalized = schema_name.strip()
    if normalized == "public":
        raise RuleTenantContextError(
            "Rules engine cannot access tenant rules in the 'public' schema."
        )
    return normalized


def normalize_rule_name(name: str) -> str:
    """
    Normalize a rule name by stripping surrounding whitespace and lowercasing.

    Args:
        name (str): Raw rule identifier.

    Returns:
        str: Normalized non-empty rule name.

    Raises:
        ValueError: ``name`` is not a string or is blank after stripping.
    """
    if not isinstance(name, str):
        raise ValueError("Rule name must be a string.")
    normalized = name.strip().lower()
    if not normalized:
        raise ValueError("Rule name must not be empty.")
    return normalized


def parse_semver(version: str) -> tuple[int, int, int]:
    """
    Parse a strict ``major.minor.patch`` semantic version string.

    Args:
        version (str): Semantic version string such as ``"1.2.3"``.

    Returns:
        tuple[int, int, int]: ``(major, minor, patch)`` integer triple.

    Raises:
        ValueError:
        - ``version`` is not a string or does not have three dot-separated parts.
        - Any part is not a base-10 integer or is negative.
        - Version is below ``1.0.0``.
    """
    if not isinstance(version, str):
        raise ValueError("Version must be a string in 'major.minor.patch' format.")
    parts = version.strip().split(".")
    if len(parts) != 3:
        raise ValueError("Version must be in 'major.minor.patch' format.")
    parsed = _parse_semver_parts(parts)
    if parsed == (0, 0, 0) or parsed[0] < 1:
        raise ValueError("Version must be greater than or equal to '1.0.0'.")
    return parsed


def _parse_semver_parts(parts: list[str]) -> tuple[int, int, int]:
    """
    Convert three version strings into non-negative integers.
    """
    values: list[int] = []
    for raw in parts:
        if not raw.isdigit():
            raise ValueError(f"Invalid semantic version segment: '{raw}'.")
        values.append(int(raw))
    return values[0], values[1], values[2]


def canonical_json_bytes(value: Any) -> bytes:
    """
    Serialize a JSON-compatible value deterministically as UTF-8 bytes.

    Args:
        value (Any): JSON-serializable object.

    Returns:
        bytes: Canonical compact UTF-8 JSON representation.

    Raises:
        RulePayloadLimitError: Value cannot be serialized as strict JSON.
    """
    try:
        rendered = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise RulePayloadLimitError(
            f"Value is not valid strict JSON: {exc}",
            code="invalid_json_payload",
        ) from exc
    return rendered.encode("utf-8")


def check_json_byte_size(value: Any, *, max_bytes: int, label: str) -> int:
    """
    Verify that the canonical JSON byte length of ``value`` stays within ``max_bytes``.

    Args:
        value (Any): JSON-serializable payload or snapshot.
        max_bytes (int): Inclusive upper bound in UTF-8 bytes.
        label (str): Human-readable name included in error messages.

    Returns:
        int: Actual canonical UTF-8 byte length.

    Raises:
        RulePayloadLimitError: Serialized byte length exceeds ``max_bytes``.
    """
    raw = canonical_json_bytes(value)
    size = len(raw)
    if size > max_bytes:
        raise RulePayloadLimitError(
            f"{label} size ({size} bytes) exceeds limit ({max_bytes} bytes).",
            code="payload_size_exceeded",
            details={"size_bytes": size, "max_bytes": max_bytes, "label": label},
        )
    return size


def compute_content_digest(
    *,
    input_schema: Mapping[str, Any],
    output_schema: Mapping[str, Any],
    rule: Mapping[str, Any],
    context: Mapping[str, Any],
) -> str:
    """
    Compute a SHA-256 hex digest over a rule's executable JSON fields.

    Args:
        input_schema (Mapping[str, Any]): Input JSON Schema.
        output_schema (Mapping[str, Any]): Output JSON Schema.
        rule (Mapping[str, Any]): Rule workflow DSL document.
        context (Mapping[str, Any]): Static read-only configuration context.

    Returns:
        str: Lowercase 64-character SHA-256 hex digest.
    """
    payload = {
        "input_schema": dict(input_schema),
        "output_schema": dict(output_schema),
        "rule": dict(rule),
        "context": dict(context),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def build_revision_token(rule_obj: AbstractRuleEngineRules) -> str:
    """
    Compute an optimistic-concurrency revision token for a persisted rule row.

    Changes whenever the row's status, version, description, executable JSON
    content, soft-delete flag, or ``modified`` timestamp changes.

    Args:
        rule_obj (AbstractRuleEngineRules): Rule model instance.

    Returns:
        str: Deterministic 32-character hex token.
    """
    digest = compute_content_digest(
        input_schema=rule_obj.input_schema,
        output_schema=rule_obj.output_schema,
        rule=rule_obj.rule,
        context=rule_obj.context,
    )
    modified = rule_obj.modified.isoformat() if rule_obj.modified else ""
    parts = [
        str(rule_obj.pk or ""),
        rule_obj.name,
        str(rule_obj.version or ""),
        rule_obj.status,
        rule_obj.description,
        str(bool(rule_obj.is_removed)),
        modified,
        digest,
    ]
    raw = "|".join(parts).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]
