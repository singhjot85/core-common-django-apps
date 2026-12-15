"""
Exercise the single quick action API and automatic class registration.
"""

import json

import pytest
from django.contrib.messages import get_messages
from django.test import Client, override_settings
from django.urls import reverse

from core.apps.tenants.factories import TenantFactory
from core.apps.users.factories import UserFactory
from core.exceptions import RegistryException
from core.libraries.admin_settings.quick_actions import (
    ActionSubType,
    BaseQuickAction,
    GetActionRequest,
    GetActionResponse,
    PostActionRequest,
    PostActionResponse,
    QuickActionError,
    admin_quick_action_public_registry,
    admin_quick_action_tenant_registry,
)
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site


def test_action_registry_requires_scope():
    """
    Reject a concrete action without a public or tenant site scope.
    """
    with pytest.raises(ValueError, match="at least one site scope"):

        class UnscopedAction(BaseQuickAction):
            key = "tests.unscoped"
            label = "Unscoped"
            action_sub_type = ActionSubType.ACTION_BUTTON
            admin_order = 100

            def has_permission(self, request, site):
                return True

            def post(self, action_request):
                return PostActionResponse()


def test_action_registry_separates_public_and_tenant_sites(rf, demo_actions):
    """
    Keep tenant-only actions off the public dashboard by default.
    """
    button, search = demo_actions

    assert button.key in private_admin_site.get_quick_action_keys(rf.get("/admin/"))
    assert search.key in private_admin_site.get_quick_action_keys(rf.get("/admin/"))
    assert admin_quick_action_public_registry.get(button.key) is None
    assert button.key not in public_admin_site.get_quick_action_keys(rf.get("/admin/"))


@pytest.fixture(scope="module")
def demo_actions():
    """
    Define two test actions and remove their registry entries after this module.
    """

    class ActionButton(BaseQuickAction):
        key = "tests.open_customers"
        label = "Open customers"
        action_sub_type = ActionSubType.ACTION_BUTTON
        is_tenant_scoped = True
        admin_order = 100

        def has_permission(self, request, site):
            """
            Permit superusers on the active admin site.
            """
            return request.user.is_superuser

        def post(self, action_request):
            """
            Return an app-owned admin destination.
            """
            assert isinstance(action_request, PostActionRequest)
            return PostActionResponse(
                message="Opening customers",
                redirect_url=reverse("private_admin:crm_customer_changelist"),
            )

    class SearchAction(BaseQuickAction):
        key = "tests.pick_customer"
        label = "Pick a customer"
        action_sub_type = ActionSubType.SEARCH_BAR
        is_tenant_scoped = True
        admin_order = 101

        def has_permission(self, request, site):
            """
            Permit superusers on the active admin site.
            """
            return request.user.is_superuser

        def get(self, action_request):
            """
            Return a choice or a user-safe search error.
            """
            assert isinstance(action_request, GetActionRequest)
            query = action_request.data["query"]
            if query == "error":
                raise QuickActionError("Search is unavailable.")
            return GetActionResponse(
                data={"results": [{"id": "customer-1", "label": f"Customer {query}"}]}
            )

        def post(self, action_request):
            """
            Recheck the selected ID before reporting success.
            """
            if action_request.data.get("selection_id") != "customer-1":
                raise QuickActionError("Choose a current customer.")
            return PostActionResponse(message="Customer selected")

    yield ActionButton, SearchAction
    admin_quick_action_tenant_registry.unregister(ActionButton.key)
    admin_quick_action_tenant_registry.unregister(SearchAction.key)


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


def payload(action, method, data):
    """
    Build the public envelope sent by the client-side action service.
    """
    return {
        "action_key": action.key,
        "action_type": method,
        "action_sub_type": action.action_sub_type.value,
        "data": data,
    }


def execute_url(action):
    """
    Return the single endpoint for an action on the tenant admin site.
    """
    return reverse("private_admin:quick_action_execute", args=[action.key])


@pytest.mark.django_db
class TestQuickActionView:
    def test_dashboard_renders_selected_actions_by_component(
        self, rf, monkeypatch, demo_actions
    ):
        """
        Render action button and search components only for permitted actions.
        """
        button, search = demo_actions
        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (button.key, search.key),
        )
        request = rf.get("/admin/")
        request.user = UserFactory(is_staff=True, is_superuser=False)
        request.tenant = TenantFactory.build()

        hidden = private_admin_site.index(request).render()
        request.user = UserFactory(is_staff=True, is_superuser=True)
        visible = private_admin_site.index(request).render()

        assert hidden.context_data["dashboard_quick_actions"] == []
        assert [
            action.key for action in visible.context_data["dashboard_quick_actions"]
        ] == [
            button.key,
            search.key,
        ]
        assert b"quick_actions.js" in visible.content
        assert b'data-action-sub-type="action_button"' in visible.content
        assert b'data-action-sub-type="search_bar"' in visible.content
        assert b"/execute/" in visible.content

    def test_get_and_post_dispatch_with_one_envelope(
        self, admin_client, monkeypatch, demo_actions
    ):
        """
        Dispatch both methods to one action key through the same URL.
        """
        _, search = demo_actions
        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (search.key,),
        )
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        url = execute_url(search)
        get_envelope = payload(search, "GET", {"query": "Ada"})
        get_envelope["data"] = json.dumps(get_envelope["data"])

        found = admin_client.get(url, get_envelope)
        selected = admin_client.post(
            url,
            data=json.dumps(payload(search, "POST", {"selection_id": "customer-1"})),
            content_type="application/json",
        )

        assert found.status_code == 200
        assert found.json()["data"] == {
            "results": [{"id": "customer-1", "label": "Customer Ada"}]
        }
        assert found.json()["action_type"] == "GET"
        assert selected.status_code == 200
        assert selected.json()["action_type"] == "POST"
        assert selected.json()["message"] == "Customer selected"
        assert "Customer selected" in [
            str(message) for message in get_messages(selected.wsgi_request)
        ]

    def test_action_button_returns_redirect_and_expected_errors(
        self, admin_client, monkeypatch, demo_actions
    ):
        """
        Return an app URL and report a stale search selection as JSON and a message.
        """
        button, search = demo_actions
        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (button.key, search.key),
        )
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))

        opened = admin_client.post(
            execute_url(button),
            data=json.dumps(payload(button, "POST", {})),
            content_type="application/json",
        )
        stale = admin_client.post(
            execute_url(search),
            data=json.dumps(payload(search, "POST", {"selection_id": "stale"})),
            content_type="application/json",
        )

        assert opened.status_code == 200
        assert opened.json()["redirect_url"] == reverse(
            "private_admin:crm_customer_changelist"
        )
        assert stale.status_code == 400
        assert stale.json() == {"error": "Choose a current customer."}
        assert "Choose a current customer." in [
            str(message) for message in get_messages(stale.wsgi_request)
        ]

    def test_view_rejects_mismatched_and_unauthorized_envelopes(
        self, admin_client, monkeypatch, demo_actions
    ):
        """
        Check site selection, hook permission, and envelope fields on direct calls.
        """
        button, search = demo_actions
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=False))
        monkeypatch.setattr(
            private_admin_site, "get_quick_action_keys", lambda request: ()
        )
        assert (
            admin_client.post(
                execute_url(button),
                data=json.dumps(payload(button, "POST", {})),
                content_type="application/json",
            ).status_code
            == 404
        )

        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (button.key,),
        )
        assert (
            admin_client.post(
                execute_url(button),
                data=json.dumps(payload(button, "POST", {})),
                content_type="application/json",
            ).status_code
            == 403
        )

        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))
        assert (
            admin_client.post(
                execute_url(button),
                data=json.dumps(payload(search, "POST", {})),
                content_type="application/json",
            ).status_code
            == 400
        )

    def test_post_requires_csrf(self, settings, monkeypatch, demo_actions):
        """
        Require a CSRF token for JSON POSTs to the admin-protected view.
        """
        button, _ = demo_actions
        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (button.key,),
        )
        middleware = [
            name
            for name in settings.MIDDLEWARE
            if name != "django_tenants.middleware.main.TenantMainMiddleware"
        ]
        with override_settings(MIDDLEWARE=middleware):
            client = Client(enforce_csrf_checks=True)
            client.force_login(UserFactory(is_staff=True, is_superuser=True))
            response = client.post(
                execute_url(button),
                data=json.dumps(payload(button, "POST", {})),
                content_type="application/json",
            )

        assert response.status_code == 403

    def test_post_rejects_external_redirect(self, admin_client, monkeypatch):
        """
        Refuse a hook result that would redirect staff to another host.
        """

        class UnsafeAction(BaseQuickAction):
            key = "tests.unsafe_redirect"
            label = "Unsafe redirect"
            action_sub_type = ActionSubType.ACTION_BUTTON
            is_tenant_scoped = True
            admin_order = 102

            def has_permission(self, request, site):
                """
                Permit only superusers to exercise the test action.
                """
                return request.user.is_superuser

            def post(self, action_request):
                """
                Return an external destination for rejection.
                """
                return PostActionResponse(redirect_url="//outside.example/path")

        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (UnsafeAction.key,),
        )
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))

        try:
            with pytest.raises(ValueError, match="current host"):
                admin_client.post(
                    execute_url(UnsafeAction),
                    data=json.dumps(payload(UnsafeAction, "POST", {})),
                    content_type="application/json",
                )
        finally:
            admin_quick_action_tenant_registry.unregister(UnsafeAction.key)

    def test_confirmation_is_checked_before_host_action_runs(
        self, admin_client, monkeypatch
    ):
        """
        Require confirmation even when an action does not call the base hook.
        """
        calls = []

        class ConfirmedAction(BaseQuickAction):
            key = "tests.confirmed_action"
            label = "Confirmed action"
            action_sub_type = ActionSubType.ACTION_BUTTON
            requires_confirmation = True
            is_tenant_scoped = True
            admin_order = 103

            def has_permission(self, request, site):
                """
                Permit a superuser to reach the executor.
                """
                return request.user.is_superuser

            def post(self, action_request):
                """
                Record whether the side effect ran.
                """
                calls.append(action_request)
                return PostActionResponse()

        monkeypatch.setattr(
            private_admin_site,
            "get_quick_action_keys",
            lambda request: (ConfirmedAction.key,),
        )
        admin_client.force_login(UserFactory(is_staff=True, is_superuser=True))

        try:
            denied = admin_client.post(
                execute_url(ConfirmedAction),
                data=json.dumps(payload(ConfirmedAction, "POST", {})),
                content_type="application/json",
            )
            allowed = admin_client.post(
                execute_url(ConfirmedAction),
                data=json.dumps(payload(ConfirmedAction, "POST", {"confirmed": True})),
                content_type="application/json",
            )
        finally:
            admin_quick_action_tenant_registry.unregister(ConfirmedAction.key)

        assert denied.status_code == 400
        assert denied.json() == {"error": "Confirm this action first."}
        assert allowed.status_code == 200
        assert len(calls) == 1


def test_subclass_registration_rejects_duplicate_keys(demo_actions):
    """
    Reject a duplicate key as soon as its class is defined.
    """
    button, _ = demo_actions

    with pytest.raises(RegistryException):

        class DuplicateAction(button):
            pass


def test_search_action_requires_get_hook():
    """
    Reject a search action that cannot answer a GET request.
    """

    with pytest.raises(TypeError, match="must implement get"):

        class MissingSearchHook(BaseQuickAction):
            key = "tests.missing_search_hook"
            label = "Missing search hook"
            action_sub_type = ActionSubType.SEARCH_BAR
            is_tenant_scoped = True
            admin_order = 104

            def has_permission(self, request, site):
                """
                Permit the action for this registration test.
                """
                return True

            def post(self, action_request):
                """
                Return a valid POST response.
                """
                return PostActionResponse()


def test_action_registry_requires_admin_order():
    """
    Reject a concrete action without an integer admin_order.
    """
    with pytest.raises(ValueError, match="integer admin_order"):

        class MissingOrderAction(BaseQuickAction):
            key = "tests.missing_order"
            label = "Missing order"
            action_sub_type = ActionSubType.ACTION_BUTTON
            is_tenant_scoped = True

            def has_permission(self, request, site):
                return True

            def post(self, action_request):
                return PostActionResponse()
