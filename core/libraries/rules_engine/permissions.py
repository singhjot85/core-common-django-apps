"""
Permission codenames and server-side authorization guards for the rules engine.

Codenames resolve dynamically against the active swappable rule model's
``app_label`` and ``model_name`` so host model overrides work seamlessly.
"""

from __future__ import annotations

from typing import Any

from core.libraries.rules_engine.exceptions import RulePermissionError
from core.libraries.rules_engine.model_access import get_rule_model

VIEW_CODENAME = "view"
ADD_CODENAME = "add"
CHANGE_CODENAME = "change"
DELETE_CODENAME = "delete"
EVALUATE_CODENAME = "evaluate_rule"
DEBUG_CODENAME = "debug_rule"
PUBLISH_CODENAME = "publish_rule"
RETIRE_CODENAME = "retire_rule"


def _model_perm(codename: str) -> str:
    """
    Build a full ``<app_label>.<perm_codename>`` permission string.
    """
    meta = get_rule_model()._meta
    if codename in {VIEW_CODENAME, ADD_CODENAME, CHANGE_CODENAME, DELETE_CODENAME}:
        return f"{meta.app_label}.{codename}_{meta.model_name}"
    return f"{meta.app_label}.{codename}"


def has_rule_permission(user: Any, codename: str) -> bool:
    """
    Return True when ``user`` is authenticated, active, and holds ``codename``.

    Args:
        user (Any): Django user or anonymous user object.
        codename (str): Short action or custom permission codename.

    Returns:
        bool: True if authorized, False otherwise.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if not getattr(user, "is_active", False):
        return False
    return bool(user.has_perm(_model_perm(codename)))


def _require_permission(user: Any, codename: str, action: str) -> None:
    """
    Raise ``RulePermissionError`` when ``user`` lacks the required permission.
    """
    if not has_rule_permission(user, codename):
        raise RulePermissionError(
            f"Permission denied for rule operation '{action}'.",
            code="rule_permission_denied",
            details={"permission": _model_perm(codename), "operation": action},
        )


def authorize_view(user: Any) -> None:
    """
    Require permission to view rule definitions and registered components.
    """
    _require_permission(user, VIEW_CODENAME, "view")


def authorize_add(user: Any) -> None:
    """
    Require permission to create or clone rule drafts.
    """
    _require_permission(user, ADD_CODENAME, "add")


def authorize_change(user: Any) -> None:
    """
    Require permission to update or validate rule drafts.
    """
    _require_permission(user, CHANGE_CODENAME, "change")


def authorize_delete(user: Any) -> None:
    """
    Require permission to soft-delete rule versions.
    """
    _require_permission(user, DELETE_CODENAME, "delete")


def authorize_evaluate(user: Any) -> None:
    """
    Require permission to evaluate or dry-run rules.
    """
    _require_permission(user, EVALUATE_CODENAME, "evaluate")


def authorize_debug(user: Any) -> None:
    """
    Require permission to request execution traces during dry-run debugging.
    """
    _require_permission(user, DEBUG_CODENAME, "debug")


def authorize_publish(user: Any) -> None:
    """
    Require permission to publish draft rule versions.
    """
    _require_permission(user, PUBLISH_CODENAME, "publish")


def authorize_retire(user: Any) -> None:
    """
    Require permission to retire published rule versions.
    """
    _require_permission(user, RETIRE_CODENAME, "retire")
