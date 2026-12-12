"""
Expose quick action contracts and register the built-in cache actions.
"""

from . import cache_actions  # noqa: F401
from .base import BaseQuickAction, action_registry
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
    "action_registry",
]
