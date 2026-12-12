"""
Define request and response contracts for admin quick action methods.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, Literal

from django.contrib.admin import AdminSite
from django.http import HttpRequest


class ActionSubType(StrEnum):
    """
    Select the dashboard component used to present an action.
    """

    SEARCH_BAR = "search_bar"
    ACTION_BUTTON = "action_button"


@dataclass(frozen=True)
class GetActionRequest:
    """
    Pass a GET action's data and current admin request to its hook.
    """

    action_key: str
    action_sub_type: ActionSubType
    data: dict[str, Any]
    request: HttpRequest
    site: AdminSite
    action_type: ClassVar[Literal["GET"]] = "GET"


@dataclass(frozen=True)
class PostActionRequest:
    """
    Pass a POST action's data and current admin request to its hook.
    """

    action_key: str
    action_sub_type: ActionSubType
    data: dict[str, Any]
    request: HttpRequest
    site: AdminSite
    action_type: ClassVar[Literal["POST"]] = "POST"


@dataclass(frozen=True)
class GetActionResponse:
    """
    Return data and an optional message from a GET hook.
    """

    data: dict[str, Any]
    message: str | None = None


@dataclass(frozen=True)
class PostActionResponse:
    """
    Return data, an admin message, or a same-host redirect from a POST hook.
    """

    data: dict[str, Any] = field(default_factory=dict)
    message: str | None = None
    redirect_url: str | None = None


class QuickActionError(Exception):
    """
    Report an expected hook failure with a user-safe message.
    """
