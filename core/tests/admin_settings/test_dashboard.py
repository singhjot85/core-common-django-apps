"""
Exercise the shared dashboard with the real public and tenant site registries.
"""

import re

import pytest
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.models import Permission
from django.test import override_settings
from django.urls import reverse
from django_tenants.utils import get_public_schema_name, schema_context

from core.apps.crm import get_customer_model
from core.apps.crm.factories import CustomerFactory
from core.apps.tenants.factories import TenantFactory
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site

Customer = get_customer_model()


def render_dashboard(site, rf, user, tenant, **context):
    """
    Render a site index with the same user and tenant context as an admin request.
    """
    request = rf.get("/admin/")
    request.user = user
    request.tenant = tenant
    return site.index(request, extra_context=context).render()


@pytest.mark.django_db
class TestAdminDashboard:
    def test_public_dashboard_uses_public_models(self, rf, settings):
        """
        Render public shortcuts and models through the shared template.
        """
        public_schema = get_public_schema_name()
        with (
            schema_context(public_schema),
            override_settings(ROOT_URLCONF=settings.PUBLIC_SCHEMA_URLCONF),
        ):
            user = UserFactory(is_staff=True, is_superuser=True)
            tenant = TenantFactory.build(schema_name=public_schema)
            response = render_dashboard(public_admin_site, rf, user, tenant)
            expected_url = reverse("public_admin:tenants_tenants_changelist")

        assert response.template_name == "admin_settings/index.html"
        assert b"<h1>Public Portal</h1>" in response.content
        shortcuts = response.context_data["dashboard_shortcuts"]
        assert shortcuts[0].admin_url == expected_url
        assert not any(
            app["app_label"] == "crm" for app in response.context_data["app_list"]
        )
        assert b"dashboard.css" in response.content
        assert b'id="model-groups-container"' in response.content
        assert b'id="model-filter-input"' in response.content
        assert b'id="nav-sidebar"' not in response.content
        assert b'class="addlink"' in response.content
        assert b'class="changelink"' in response.content

    def test_tenant_dashboard_filters_models_and_links_for_view_only_staff(self, rf):
        """
        Expose only permitted models and actions in the tenant dashboard.
        """
        user = UserFactory(is_staff=True)
        user.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="crm", codename="view_customer"
            )
        )
        tenant = TenantFactory.build(label="Northwind")

        response = render_dashboard(private_admin_site, rf, user, tenant)

        assert b"<h1>Northwind Portal</h1>" in response.content
        assert [app["app_label"] for app in response.context_data["app_list"]] == [
            "crm"
        ]
        model_url = reverse("private_admin:crm_customer_changelist")
        shortcuts = response.context_data["dashboard_shortcuts"]
        assert [shortcut.admin_url for shortcut in shortcuts] == [model_url]
        assert re.search(rb">\s*View\s*<", response.content)
        assert (
            reverse("private_admin:crm_customer_add").encode() not in response.content
        )

    def test_changelist_retains_django_navigation(self, rf):
        """
        Keep Django's standard model navigation on changelists.
        """
        request = rf.get(reverse("private_admin:crm_customer_changelist"))
        request.user = UserFactory(is_staff=True, is_superuser=True)
        request.tenant = TenantFactory.build()
        model_admin = private_admin_site.get_model_admin(Customer)

        response = model_admin.changelist_view(request).render()

        assert b"navigation.css" not in response.content
        assert b'id="nav-sidebar"' in response.content
        assert b'id="nav-filter"' in response.content

    def test_tenant_dashboard_only_shows_the_viewers_activity(self, rf):
        """
        Scope recent history to the current user on the active schema.
        """
        user = UserFactory(is_staff=True, is_superuser=True)
        other_user = UserFactory(is_staff=True)
        own_customer = CustomerFactory(first_name="OwnActivity", last_name="Example")
        other_customer = CustomerFactory(
            first_name="OtherActivity", last_name="Example"
        )
        LogEntry.objects.log_actions(user.pk, [own_customer], CHANGE)
        LogEntry.objects.log_actions(other_user.pk, [other_customer], CHANGE)

        response = render_dashboard(private_admin_site, rf, user, TenantFactory.build())

        assert b"OwnActivity Example" in response.content
        assert b"OtherActivity Example" not in response.content

    def test_dashboard_orders_model_shortcuts(self, rf):
        """
        Render a custom title and receive model shortcuts already sorted.
        """
        user = UserFactory(is_staff=True, is_superuser=True)

        response = render_dashboard(
            private_admin_site,
            rf,
            user,
            TenantFactory.build(),
            dashboard_title="Operations",
        )

        assert b"<h1>Operations</h1>" in response.content
        shortcuts = response.context_data["dashboard_shortcuts"]
        assert shortcuts
        assert [shortcut.order for shortcut in shortcuts] == sorted(
            shortcut.order for shortcut in shortcuts
        )

    def test_app_index_uses_modern_dashboard_template(self, rf):
        """
        Render /admin/<app>/ with the modern admin_settings app index template and CSS.
        """
        request = rf.get(reverse("private_admin:app_list", kwargs={"app_label": "crm"}))
        request.user = UserFactory(is_staff=True, is_superuser=True)
        request.tenant = TenantFactory.build()

        response = private_admin_site.app_index(request, app_label="crm").render()

        assert response.template_name == "admin_settings/app_index.html"
        assert b"dashboard.css" in response.content
        assert b'id="model-groups-container"' in response.content
        assert b'id="model-filter-input"' in response.content
        assert b'id="nav-sidebar"' not in response.content
