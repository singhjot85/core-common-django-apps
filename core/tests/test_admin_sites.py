import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.middleware import SessionMiddleware
from django.urls import reverse
from django_tenants.utils import get_public_schema_name

from core.apps.crm import get_customer_model
from core.apps.tenants import get_domain_model, get_tenant_model
from core.apps.tenants.factories import TenantFactory
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings import get_admin_settings_model
from core.libraries.admin_settings.signals import admin_context_ready
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site
from core.libraries.swappable_settings import (
    get_configuration_model,
    get_configuration_schema_model,
)
from core.libraries.swappable_settings.admin import CoreConstanceAdmin


class TestAdminSitesRegistration:
    def test_admin_settings_registered_on_both_sites(self):
        """
        Expose admin policy management in public and tenant schemas.
        """
        model = get_admin_settings_model()

        assert public_admin_site.is_registered(model)
        assert private_admin_site.is_registered(model)

    def test_public_admin_site_registered_models(self):
        """Verify public schema models are registered under public_admin_site."""
        Tenants = get_tenant_model()
        Domain = get_domain_model()
        Configuration = get_configuration_model()
        ConfigurationSchema = get_configuration_schema_model()

        assert Tenants in public_admin_site._registry
        assert Domain in public_admin_site._registry

        # Tenant-private models should NOT be in public_admin_site
        Customer = get_customer_model()
        assert Customer not in public_admin_site._registry
        assert Configuration not in public_admin_site._registry
        assert ConfigurationSchema not in public_admin_site._registry

    def test_private_admin_site_registered_models(self):
        """Verify tenant schema models are registered under private_admin_site."""
        Customer = get_customer_model()
        Configuration = get_configuration_model()
        ConfigurationSchema = get_configuration_schema_model()

        assert Customer in private_admin_site._registry
        assert Configuration in private_admin_site._registry
        assert ConfigurationSchema in private_admin_site._registry

        # Public-only tenant management models should NOT be in private_admin_site
        Tenants = get_tenant_model()
        Domain = get_domain_model()
        assert Tenants not in private_admin_site._registry
        assert Domain not in private_admin_site._registry

    def test_admin_site_headers_and_titles(self):
        """Verify titles and headers configured for both admin sites."""
        assert public_admin_site.site_header == "Public Administration"
        assert public_admin_site.site_title == "Public Admin"
        assert public_admin_site.index_title == "Public Portal"

        assert private_admin_site.site_header == "Tenant Administration"
        assert private_admin_site.site_title == "Tenant Admin"
        assert private_admin_site.index_title == "Tenant Portal"

    def test_constance_fieldset_meta_parsing(self):
        """Verify Constance fieldset metadata parsing for _SETTINGS and raw keys."""
        assert CoreConstanceAdmin.parse_fieldset_meta("CORE_USERS_SETTINGS") == {
            "source": "AppSettings",
            "app_label": "Core Users",
            "raw_key": "CORE_USERS_SETTINGS",
        }
        assert CoreConstanceAdmin.parse_fieldset_meta("CUSTOM_GROUP") == {
            "source": "RawConstances",
            "app_label": "None",
            "raw_key": "CUSTOM_GROUP",
        }


@pytest.fixture
def admin_context_request(rf):
    """
    Build an admin request with an optional middleware-resolved tenant.
    """

    def make_request(tenant=None):
        request = rf.get("/admin/")
        request.user = AnonymousUser()
        if tenant is not None:
            request.tenant = tenant
        return request

    return make_request


class TestAdminSiteContext:
    @pytest.mark.parametrize("site", [public_admin_site, private_admin_site])
    def test_signal_sends_django_context_on_both_sites(
        self, site, admin_context_request
    ):
        """
        Give host receivers the Django context, site instance, and request.
        """
        request = admin_context_request()
        received = []

        def host_receiver(sender, **kwargs):
            received.append(
                (sender, kwargs["site"], kwargs["request"], kwargs["context"])
            )
            return {"site_title": "Host console"}

        admin_context_ready.connect(host_receiver)
        try:
            context = site.each_context(request)
        finally:
            admin_context_ready.disconnect(host_receiver)

        assert received == [(type(site), site, request, context)]
        assert context["site_header"] == site.site_header
        assert context["site_title"] == "Host console"
        assert context["available_apps"] == []

    def test_tenant_context_is_request_local(self, admin_context_request):
        """
        Reusing the site for another tenant leaves the first context intact.
        """
        north = TenantFactory.build(
            schema_name="north", label="North office", public_id="tenant-north"
        )
        south = TenantFactory.build(schema_name="south", label="South office")

        north_context = private_admin_site.each_context(admin_context_request(north))
        south_context = private_admin_site.each_context(admin_context_request(south))

        assert north_context["site_title"] == "north"
        assert north_context["site_header"] == "North office"
        assert north_context["tenant"] is north
        assert north_context["tenant_schema_name"] == "north"
        assert north_context["tenant_label"] == "North office"
        assert north_context["tenant_public_id"] == "tenant-north"
        assert north_context["tenant_type"] == north.type
        assert south_context["site_title"] == "south"
        assert south_context["site_header"] == "South office"
        assert south_context["tenant"] is south
        assert private_admin_site.site_header == "Tenant Administration"

    @pytest.mark.parametrize("label", [None, ""])
    def test_blank_tenant_label_uses_schema_name(self, admin_context_request, label):
        """
        Use the schema name for the header when the tenant has no display label.
        """
        tenant = TenantFactory.build(schema_name="north", label=label)

        context = private_admin_site.each_context(admin_context_request(tenant))

        assert context["site_header"] == "north"
        assert context["tenant_label"] == label

    def test_public_site_and_public_or_tenantless_requests_keep_defaults(
        self, admin_context_request
    ):
        """
        Apply tenant branding only to tenant-site requests for a private schema.
        """
        tenant = TenantFactory.build()
        public = TenantFactory.build(schema_name=get_public_schema_name())
        cases = (
            (public_admin_site, tenant),
            (private_admin_site, public),
            (private_admin_site, None),
        )

        for site, request_tenant in cases:
            context = site.each_context(admin_context_request(request_tenant))

            assert context["site_title"] == site.site_title
            assert context["site_header"] == site.site_header
            assert "tenant" not in context

    def test_host_overrides_win_after_all_receivers_run(self, admin_context_request):
        """
        Merge returned overrides after tenant defaults and later mutations.
        """
        tenant = TenantFactory.build(schema_name="north", label="North office")

        def host_receiver(sender, **kwargs):
            return {"site_header": "Host console"}

        def later_receiver(sender, context, **kwargs):
            context["site_header"] = "Another default"

        admin_context_ready.connect(host_receiver)
        admin_context_ready.connect(later_receiver)
        try:
            context = private_admin_site.each_context(admin_context_request(tenant))
        finally:
            admin_context_ready.disconnect(later_receiver)
            admin_context_ready.disconnect(host_receiver)

        assert context["site_header"] == "Host console"
        assert context["site_title"] == "north"


def _attach_session(request):
    """Attach a real persisted Django session to a RequestFactory request."""
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    return request


@pytest.mark.django_db
class TestAdminSiteAuth:
    @pytest.mark.parametrize("site", [public_admin_site, private_admin_site])
    def test_unauthenticated_login_redirects_to_default_login_url(self, rf, site):
        """Unauthenticated visitors to admin login are redirected to settings.LOGIN_URL."""
        request = _attach_session(rf.get("/admin/login/"))
        request.user = AnonymousUser()

        response = site.login(request)

        assert response.status_code == 302
        assert response.url == settings.LOGIN_URL

    def test_unauthenticated_login_preserves_safe_next(self, rf):
        """Safe next query parameter is preserved when redirecting to default login."""
        request = _attach_session(rf.get("/admin/login/?next=/admin/users/"))
        request.user = AnonymousUser()

        response = private_admin_site.login(request)

        assert response.status_code == 302
        assert response.url == f"{settings.LOGIN_URL}?next=%2Fadmin%2Fusers%2F"

    def test_unauthenticated_login_rejects_external_next(self, rf):
        """External next parameter is dropped to prevent open redirects."""
        request = _attach_session(rf.get("/admin/login/?next=https://evil.com/phish"))
        request.user = AnonymousUser()

        response = private_admin_site.login(request)

        assert response.status_code == 302
        assert response.url == settings.LOGIN_URL

    def test_authenticated_staff_login_redirects_to_index(self, rf):
        """Authenticated staff users hitting admin login go straight to the dashboard."""
        request = _attach_session(rf.get("/admin/login/"))
        request.user = UserFactory(is_staff=True)

        response = private_admin_site.login(request)

        assert response.status_code == 302
        assert response.url == reverse("private_admin:index")

    def test_authenticated_non_staff_login_does_not_redirect_to_login_url(self, rf):
        """Authenticated non-staff users stay on Django's error page instead of looping."""
        request = _attach_session(rf.get("/admin/login/?next=/admin/"))
        request.user = UserFactory(is_staff=False)

        response = private_admin_site.login(request)

        assert response.status_code == 200

    @pytest.mark.parametrize("site", [public_admin_site, private_admin_site])
    @pytest.mark.parametrize("method", ["get", "post"])
    def test_logout_flushes_session_clears_cookies_and_redirects_to_root(
        self, rf, site, method
    ):
        """Admin logout invalidates the session, clears session/JWT cookies, and redirects to /."""
        user = UserFactory(is_staff=True)
        request = _attach_session(getattr(rf, method)("/admin/logout/"))
        request.user = user
        request.session["_auth_user_id"] = str(user.pk)
        request.session.save()
        original_session_key = request.session.session_key

        response = site.logout(request)

        assert response.status_code == 302
        assert response.url == "/"
        assert request.session.session_key != original_session_key
        assert "_auth_user_id" not in request.session
        assert response.cookies[settings.SESSION_COOKIE_NAME].value == ""
        assert response.cookies[settings.ACCESS_TOKEN_COOKIE_NAME].value == ""
        assert response.cookies[settings.REFRESH_TOKEN_COOKIE_NAME].value == ""
