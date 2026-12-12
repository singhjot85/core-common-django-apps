"""
Exercise the Fixture Management quick action and its admin page.
"""

import json

import pytest
from django.test import Client, override_settings
from django.urls import reverse

from core.apps.tenants.factories import TenantFactory
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings.quick_actions import (
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
)
from core.libraries.admin_settings.quick_actions.actions import (
    FixtureManagementAction,
)
from core.libraries.admin_settings.sites import private_admin_site


@pytest.fixture
def admin_client(settings):
    """
    Exercise the admin URL without tenant-domain routing in library tests.
    """
    middleware = [
        name
        for name in settings.MIDDLEWARE
        if name != "django_tenants.middleware.main.TenantMainMiddleware"
    ]
    with override_settings(MIDDLEWARE=middleware):
        yield Client()


def test_fixture_action_is_registered_on_both_sites():
    """
    Make the action available to public and tenant dashboards.
    """
    assert (
        admin_quick_action_public_registry.get(FixtureManagementAction.key)
        is FixtureManagementAction
    )
    assert (
        admin_quick_action_tenant_registry.get(FixtureManagementAction.key)
        is FixtureManagementAction
    )


@pytest.mark.django_db
class TestFixtureManagementAction:
    def test_permission_requires_superuser(self, rf):
        """
        Hide and reject the action for staff users who are not superusers.
        """
        request = rf.get("/admin/")
        request.user = UserFactory(is_staff=True, is_superuser=False)
        assert not FixtureManagementAction().has_permission(request, private_admin_site)

        request.user = UserFactory(is_staff=True, is_superuser=True)
        assert FixtureManagementAction().has_permission(request, private_admin_site)

    def test_dashboard_shows_action_only_to_superusers(self, rf):
        """
        Render the action button for superusers on the tenant dashboard.
        """
        request = rf.get("/admin/")
        request.user = UserFactory(is_staff=True, is_superuser=False)
        request.tenant = TenantFactory.build()

        hidden = private_admin_site.index(request).render()
        request.user = UserFactory(is_staff=True, is_superuser=True)
        visible = private_admin_site.index(request).render()

        assert FixtureManagementAction.key not in [
            action.key for action in hidden.context_data["dashboard_quick_actions"]
        ]
        assert FixtureManagementAction.key in [
            action.key for action in visible.context_data["dashboard_quick_actions"]
        ]
        assert b"Fixture Management" in visible.content

    def test_action_redirects_to_hello_world_page(self, admin_client):
        """
        Execute the action and render the placeholder page it points at.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        envelope = {
            "action_key": FixtureManagementAction.key,
            "action_type": "POST",
            "action_sub_type": FixtureManagementAction.action_sub_type.value,
            "data": {},
        }

        response = admin_client.post(
            reverse(
                "private_admin:quick_action_execute",
                args=[FixtureManagementAction.key],
            ),
            data=json.dumps(envelope),
            content_type="application/json",
        )

        assert response.status_code == 200
        assert response.json()["redirect_url"] == reverse(
            "private_admin:fixture_management"
        )
        page = admin_client.get(reverse("private_admin:fixture_management"))
        assert page.status_code == 200
        assert b"Fixture Management" in page.content
        assert b"Hello world" in page.content

    def test_page_rejects_non_superuser_staff(self, admin_client):
        """
        Keep the page superuser-only even when a staff user opens it directly.
        """
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=False))
        response = admin_client.get(reverse("private_admin:fixture_management"))

        assert response.status_code == 403
