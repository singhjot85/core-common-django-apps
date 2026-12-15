"""
Register app-independent quick action classes without running their hooks.
"""

import inspect
import re
from abc import ABC, abstractmethod
from typing import Any

from django.contrib.admin import AdminSite
from django.http import HttpRequest

from ..registry import (
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
)
from .contracts import (
    ActionSubType,
    GetActionRequest,
    GetActionResponse,
    PostActionRequest,
    PostActionResponse,
)


class BaseQuickAction(ABC):
    """
    Define permission and method hooks for an admin dashboard action.

    Concrete subclasses register on definition. Their hooks run only during
    authorized admin requests, never during application startup.
    """

    key: str = ""
    label: str = ""
    action_sub_type: ActionSubType
    requires_confirmation: bool = False
    is_tenant_scoped: bool = False
    is_public_scoped: bool = False
    admin_order: int | None = None

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """
        Validate and register each complete action by its namespaced key.
        """
        super().__init_subclass__(**kwargs)

        if cls._is_valid_action():
            if cls.is_tenant_scoped:
                admin_quick_action_tenant_registry.register(cls, key=cls.key)

            if cls.is_public_scoped:
                admin_quick_action_public_registry.register(cls, key=cls.key)

    @classmethod
    def _is_valid_action(cls) -> bool:
        """
        Validate a concrete action before registration.
        """
        if inspect.isabstract(cls):
            return False

        if not isinstance(cls.key, str) or not re.fullmatch(
            r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", cls.key
        ):
            raise ValueError(
                "Quick action keys must be namespaced, such as app.action."
            )

        if not isinstance(cls.label, str) or not cls.label.strip():
            raise ValueError("Quick actions need a label.")

        if not isinstance(cls.action_sub_type, ActionSubType):
            raise ValueError("Quick actions need a valid action_sub_type.")
        if not cls.is_tenant_scoped and not cls.is_public_scoped:
            raise ValueError("Quick actions need at least one site scope.")
        if not isinstance(cls.admin_order, int) or isinstance(cls.admin_order, bool):
            raise ValueError("Quick actions need an integer admin_order.")
        if (
            cls.action_sub_type == ActionSubType.SEARCH_BAR
            and cls.get is BaseQuickAction.get
        ):
            raise TypeError("Search bar actions must implement get().")

        return True

    @abstractmethod
    def has_permission(self, request: HttpRequest, site: AdminSite) -> bool:
        """
        Return whether this user can see and execute the action on this site.
        """

    def get(self, action_request: GetActionRequest) -> GetActionResponse:
        """
        Return read-only search results for search bar actions.
        """
        raise NotImplementedError

    @abstractmethod
    def post(self, action_request: PostActionRequest) -> PostActionResponse:
        """
        Execute the action after checking any submitted selection in scope.
        """
