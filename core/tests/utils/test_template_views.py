"""
Unit tests for CoreTemplateView i18n, opt-in context flags, routing, and SetLanguageView.
"""

import pytest
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, override_settings

from core.apps.crm import get_customer_preference_model
from core.apps.crm.constants import PreferenceDataTypeChoices
from core.apps.crm.factories import CustomerFactory, CustomerPreferenceTypeFactory
from core.apps.users.api.template_views import LoginView
from core.apps.users.factories import UserFactory
from core.utils.views.template import (
    CoreTemplateView,
    SetLanguageView,
    _get_next_from_request,
    get_auth_redirect_url,
    is_safe_redirect_url,
)

CustomerPreference = get_customer_preference_model()


class _BareTemplateView(CoreTemplateView):
    """Minimal CoreTemplateView with all opt-in flags left at default False."""

    template_name = "core/views/auth_view.jinja"


class _SampleTemplateView(CoreTemplateView):
    """CoreTemplateView enabling routing and language context for unit tests."""

    template_name = "core/views/auth_view.jinja"
    include_auth_routes = True
    include_redirect_url = True
    include_language_context = True


class TestCoreTemplateViewLanguageAndRouting:
    """Tests for CoreTemplateView opt-in flags, language property, cookies, and routing."""

    def test_bare_core_template_view_injects_no_optional_context(self):
        """By default all include_* flags are False so optional context is not injected."""
        factory = RequestFactory()
        request = factory.get("/login/")
        view = _BareTemplateView()
        view.setup(request)

        context = view.get_context_data()

        for key in (
            "login_action",
            "otp_login_phone_action",
            "sso_google_url",
            "PROJECT_LABEL",
            "login_url",
            "privacy_url",
            "landing_page_url",
            "current_lang",
            "labels",
        ):
            assert key not in context

    def test_query_lang_overrides_cookie_and_persists_cookie(self):
        """Valid ?lang= sets current_lang, localizes labels, and sets language cookie."""
        factory = RequestFactory()
        request = factory.get("/login/?lang=es")
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")
        request.COOKIES[cookie_name] = "fr"

        response = LoginView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["current_lang"] == "es"
        assert response.context_data["labels"].get("sign_in") == "Iniciar sesión"
        assert response.cookies[cookie_name].value == "es"

    def test_cookie_lang_used_when_query_absent(self):
        """Language cookie is used when ?lang= is not provided."""
        factory = RequestFactory()
        request = factory.get("/login/")
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")
        request.COOKIES[cookie_name] = "fr"

        response = LoginView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["current_lang"] == "fr"
        assert response.context_data["labels"].get("sign_in") == "Se connecter"
        assert cookie_name not in response.cookies

    @override_settings(LANGUAGE_CODE="en-us")
    def test_unsupported_query_lang_falls_back_to_default(self):
        """Unsupported ?lang= is ignored and does not overwrite cookie."""
        factory = RequestFactory()
        request = factory.get("/login/?lang=xx")
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        response = LoginView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["current_lang"] == "en-us"
        assert cookie_name not in response.cookies

    def test_language_property_and_routing_context(self):
        """language property resolves request lang and opt-in routing flags populate URLs."""
        factory = RequestFactory()
        request = factory.get("/login/?lang=es&next=/dashboard/")
        view = _SampleTemplateView()
        view.setup(request)

        assert view.language == "es"
        context = view.get_context_data()

        assert context["logout_url"] == "/logout/"
        assert context["landing_page_url"] == "/"
        assert context["redirect_url"] == "/dashboard/"
        assert context["current_lang"] == "es"
        assert "supported_languages" in context
        assert "login_action" not in context
        assert "sso_google_url" not in context

    def test_get_next_from_request_and_same_hosts_only_validation(self):
        """_get_next_from_request extracts next and is_safe_redirect_url enforces same_hosts_only."""
        factory = RequestFactory()
        req = factory.get("/login/?next=%20/dashboard/%20")
        assert _get_next_from_request(req) == "/dashboard/"
        assert get_auth_redirect_url(req, same_hosts_only=True) == "/dashboard/"
        assert is_safe_redirect_url(req, "/dashboard/", same_hosts_only=True) is True
        assert (
            is_safe_redirect_url(
                req, "https://evil.example.com/phish", same_hosts_only=True
            )
            is False
        )


class TestSetLanguageView:
    """Tests for SetLanguageView language switching and redirect validation."""

    def test_post_valid_lang_sets_cookie_and_redirects_to_next(self):
        """POST with valid lang and safe next sets language cookie and redirects."""
        factory = RequestFactory()
        request = factory.post("/set-language/", {"lang": "es", "next": "/dashboard/"})
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        response = SetLanguageView.as_view()(request)

        assert response.status_code == 302
        assert response.url == "/dashboard/"
        assert response.cookies[cookie_name].value == "es"

    def test_get_valid_lang_uses_referer_fallback(self):
        """GET without next falls back to safe HTTP_REFERER."""
        factory = RequestFactory()
        request = factory.get(
            "/set-language/?lang=fr",
            HTTP_REFERER="/profile/",
        )
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        response = SetLanguageView.as_view()(request)

        assert response.status_code == 302
        assert response.url == "/profile/"
        assert response.cookies[cookie_name].value == "fr"

    def test_rejects_open_redirect_and_invalid_language(self):
        """External next URL falls back to '/' and unsupported lang sets no cookie."""
        factory = RequestFactory()
        request = factory.post(
            "/set-language/",
            {"lang": "xx", "next": "https://evil.example.com/steal"},
        )
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        response = SetLanguageView.as_view()(request)

        assert response.status_code == 302
        assert response.url == "/"
        assert cookie_name not in response.cookies

    @pytest.mark.django_db
    def test_authenticated_set_language_persists_cookie_and_customer_preference(self):
        """Authenticated /set-language/ sets cookie and upserts language CustomerPreference."""
        user = UserFactory()
        customer = CustomerFactory(user=user)
        pref_type = CustomerPreferenceTypeFactory(
            code="language",
            data_type=PreferenceDataTypeChoices.CHOICES,
            values=["en", "hi", "es", "fr"],
        )
        factory = RequestFactory()
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        req1 = factory.post("/set-language/", {"lang": "es", "next": "/dashboard/"})
        req1.user = user
        res1 = SetLanguageView.as_view()(req1)

        assert res1.status_code == 302
        assert res1.cookies[cookie_name].value == "es"
        pref = CustomerPreference.objects.get(
            customer=customer, preference_type=pref_type
        )
        assert pref.value == "es"

        req2 = factory.post("/set-language/", {"lang": "fr", "next": "/dashboard/"})
        req2.user = user
        res2 = SetLanguageView.as_view()(req2)

        assert res2.status_code == 302
        assert res2.cookies[cookie_name].value == "fr"
        pref.refresh_from_db()
        assert pref.value == "fr"

    @pytest.mark.django_db
    def test_unauthenticated_set_language_sets_cookie_only(self):
        """Anonymous /set-language/ sets language cookie without touching CustomerPreference."""
        factory = RequestFactory()
        request = factory.post("/set-language/", {"lang": "es", "next": "/"})
        request.user = AnonymousUser()
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        response = SetLanguageView.as_view()(request)

        assert response.status_code == 302
        assert response.cookies[cookie_name].value == "es"
        assert CustomerPreference.objects.count() == 0

    @pytest.mark.django_db
    def test_authenticated_set_language_in_public_schema_sets_cookie_safely(
        self, public_schema
    ):
        """Authenticated /set-language/ in public schema sets cookie and no-ops CRM persistence."""
        user = UserFactory()
        factory = RequestFactory()
        request = factory.post("/set-language/", {"lang": "es", "next": "/"})
        request.user = user
        cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")

        response = SetLanguageView.as_view()(request)

        assert response.status_code == 302
        assert response.cookies[cookie_name].value == "es"
