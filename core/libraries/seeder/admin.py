"""
Contribute the seeder admin page to the core admin sites.
"""

from django.contrib.admin import AdminSite
from django.http import HttpRequest
from django.urls import reverse

from core.libraries.admin_settings.quick_actions.base import BaseQuickAction
from core.libraries.admin_settings.quick_actions.contracts import (
    ActionSubType,
    PostActionRequest,
    PostActionResponse,
)


class FixtureManagementAction(BaseQuickAction):
    """
    Open the fixture management page on the active admin site.
    """

    key = "admin_settings.fixture_management"
    label = "Fixture Management"
    action_sub_type = ActionSubType.ACTION_BUTTON
    is_public_scoped = True
    is_tenant_scoped = True
    admin_order = 3

    def has_permission(self, request: HttpRequest, site: AdminSite) -> bool:
        """
        Limit fixture management to superusers.
        """
        return request.user.is_superuser

    def post(self, action_request: PostActionRequest) -> PostActionResponse:
        """
        Redirect to the fixture management page on the current host.
        """
        return PostActionResponse(
            redirect_url=reverse(f"{action_request.site.name}:fixture_management")
        )
