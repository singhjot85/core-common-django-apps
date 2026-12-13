"""
Expose quick action contracts and register the built-in cache actions.
"""

from ..registry import (
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
)
from . import actions  # noqa: F401
from .base import BaseQuickAction
from .contracts import (
    ActionSubType,
    GetActionRequest,
    GetActionResponse,
    PostActionRequest,
    PostActionResponse,
    QuickActionError,
)

__all__ = [
    "ActionSubType",
    "BaseQuickAction",
    "GetActionRequest",
    "GetActionResponse",
    "PostActionRequest",
    "PostActionResponse",
    "QuickActionError",
    "admin_quick_action_public_registry",
    "admin_quick_action_tenant_registry",
]
