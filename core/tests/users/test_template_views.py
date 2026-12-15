"""
Unit tests for User Authentication Template Views.
"""

from unittest.mock import MagicMock

import pytest
from constance.test import override_config
from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, override_settings
from django.urls import reverse

from core.apps.users.api.template_views import (
    ForgotPasswordView,
    LoginView,
    LogoutView,
    RegisterView,
    SignupView,
)


class TestAuthTemplateViews:
    """Test suite for LoginView, SignupView, RegisterView, and ForgotPasswordView."""

    def test_login_view_context_and_rendering(self):
        """Verify LoginView sets signin initial tab and renders HTTP 200."""
        factory = RequestFactory()
        request = factory.get("/login/")
        response = LoginView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["initial_tab"] == "signin"
        assert response.context_data["initial_method"] == "password"
        assert "login_action" in response.context_data
        assert "otp_send_action" in response.context_data
        assert "otp_verify_action" in response.context_data

        # Check rendered HTML contains signin tab element
        content = response.rendered_content
        assert 'data-auth-tab="signin"' in content
        assert 'data-auth-tab="signup"' in content

    def test_signup_view_context_and_rendering(self):
        """Verify SignupView sets signup initial tab and renders HTTP 200."""
        factory = RequestFactory()
        request = factory.get("/signup/")
        response = SignupView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["initial_tab"] == "signup"
        assert "signup_action" in response.context_data

    def test_register_view_is_signup_alias(self):
        """Verify RegisterView is an alias/subclass of SignupView."""
        assert issubclass(RegisterView, SignupView)
        factory = RequestFactory()
        request = factory.get("/register/")
        response = RegisterView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["initial_tab"] == "signup"

    def test_forgot_password_view_context(self):
        """Verify ForgotPasswordView sets show_forgot_password flag."""
        factory = RequestFactory()
        request = factory.get("/forgot-password/")
        response = ForgotPasswordView.as_view()(request)

        assert response.status_code == 200
        assert response.context_data["show_forgot_password"] is True
        assert "forgot_password_action" in response.context_data

    def test_ui_endpoints_url_reversal(self):
        """Verify named UI endpoints reverse correctly."""
        assert reverse("ui-root") == "/"
        assert reverse("ui-login") == "/login/"
        assert reverse("ui-signup") == "/signup/"
        assert reverse("ui-register") == "/register/"
        assert reverse("ui-forgot-password") == "/forgot-password/"
        assert reverse("ui-logout") == "/logout/"
        assert reverse("set-language") == "/set-language/"

    def test_login_view_authenticated_user_redirects_safely(self):
        """Authenticated users visiting /login/ should be safely redirected."""
        factory = RequestFactory()
        request = factory.get("/login/?next=/dashboard/")
        mock_user = MagicMock()
        mock_user.is_authenticated = True
        request.user = mock_user

        response = LoginView.as_view()(request)
        assert response.status_code == 302
        assert response.url == "/dashboard/"

    def test_login_view_authenticated_user_rejects_open_redirect(self):
        """Authenticated users with external redirect target should fall back to safe default."""

        factory = RequestFactory()
        mock_user = MagicMock()
        mock_user.is_authenticated = True

        # External host rejected
        request = factory.get("/login/?next=https://evil.com/phishing")
        request.user = mock_user
        response = LoginView.as_view()(request)
        assert response.status_code == 302
        assert response.url == "/"

        # Scheme-relative URL rejected
        request_proto = factory.get("/login/?next=//evil.com/phishing")
        request_proto.user = mock_user
        response_proto = LoginView.as_view()(request_proto)
        assert response_proto.status_code == 302
        assert response_proto.url == "/"

        # In-app host allowed
        request_inapp = factory.get("/login/?next=http://testserver/dashboard/")
        request_inapp.user = mock_user
        response_inapp = LoginView.as_view()(request_inapp)
        assert response_inapp.status_code == 302
        assert response_inapp.url == "http://testserver/dashboard/"

    def test_login_view_authenticated_user_does_not_self_redirect_loop(self):
        """Authenticated user at / when LOGIN_REDIRECT_URL=/ must not 302-loop onto itself."""
        factory = RequestFactory()
        request = factory.get("/")
        mock_user = MagicMock()
        mock_user.is_authenticated = True
        request.user = mock_user

        response = LoginView.as_view()(request)
        assert response.status_code == 200

    def test_login_view_otp_only_mode(self):
        """When password login is disabled, auth_mode is otp_only and initial_method is otp."""
        factory = RequestFactory()
        request = factory.get("/login/")
        with override_config(
            CORE_USERS_ENABLE_PASSWORD_LOGIN=False,
            CORE_USERS_ENABLE_OTP_LOGIN=True,
        ):
            response = LoginView.as_view()(request)
            assert response.status_code == 200
            assert response.context_data["auth_mode"] == "otp_only"
            assert response.context_data["initial_method"] == "otp"
            assert "login_action" not in response.context_data
            assert "otp_login_phone_action" in response.context_data

    def test_social_login_disabled_omits_social_urls(self):
        """When ENABLE_SOCIAL_LOGIN is False, social SSO URLs are omitted from context."""
        factory = RequestFactory()
        request = factory.get("/login/")
        with override_config(CORE_USERS_ENABLE_SOCIAL_LOGIN=False):
            response = LoginView.as_view()(request)
            assert response.status_code == 200
            assert "sso_google_url" not in response.context_data

    def test_signup_and_register_redirect_authenticated_users(self):
        """Authenticated users visiting /signup/ or /register/ are redirected safely."""
        factory = RequestFactory()
        mock_user = MagicMock()
        mock_user.is_authenticated = True

        for view_cls, path_str in (
            (SignupView, "/signup/"),
            (RegisterView, "/register/"),
        ):
            request = factory.get(f"{path_str}?next=/dashboard/")
            request.user = mock_user
            response = view_cls.as_view()(request)
            assert response.status_code == 302
            assert response.url == "/dashboard/"

    def test_forgot_password_does_not_redirect_authenticated_users(self):
        """ForgotPasswordView renders even when user is authenticated."""
        factory = RequestFactory()
        request = factory.get("/forgot-password/")
        mock_user = MagicMock()
        mock_user.is_authenticated = True
        request.user = mock_user

        response = ForgotPasswordView.as_view()(request)
        assert response.status_code == 200
        assert response.context_data["show_forgot_password"] is True

    @pytest.mark.django_db
    def test_logout_view_clears_auth_cookies_and_redirects(self):
        """LogoutView clears JWT cookies and redirects to safe next or ui-login."""
        factory = RequestFactory()
        request = factory.post("/logout/", {"next": "/goodbye/"})
        SessionMiddleware(lambda r: None).process_request(request)
        request.session.save()

        response = LogoutView.as_view()(request)
        assert response.status_code == 302
        assert response.url == "/goodbye/"
        assert response.cookies[settings.ACCESS_TOKEN_COOKIE_NAME].value == ""
        assert response.cookies[settings.REFRESH_TOKEN_COOKIE_NAME].value == ""

    @pytest.mark.django_db
    def test_logout_view_rejects_external_next_and_defaults_to_login(self):
        """LogoutView rejects unsafe next URL and falls back to ui-login."""
        factory = RequestFactory()
        request = factory.get("/logout/?next=https://evil.com/phish")
        SessionMiddleware(lambda r: None).process_request(request)
        request.session.save()

        response = LogoutView.as_view()(request)
        assert response.status_code == 302
        assert response.url == "/login/"

    def test_login_view_uses_auth_redirect_resolver_for_authenticated_user(self):
        """Authenticated user visiting LoginView is redirected via AUTH_REDIRECT_RESOLVER."""
        request = RequestFactory().get("/login/")
        mock_user = MagicMock()
        mock_user.is_authenticated = True
        mock_user.is_staff = True
        request.user = mock_user

        with override_settings(
            CORE_USERS_SETTINGS={
                "AUTH_REDIRECT_RESOLVER": f"{__name__}._template_role_resolver"
            }
        ):
            response = LoginView.as_view()(request)

        assert response.status_code == 302
        assert response.url == "/admin/"


def _template_role_resolver(request, *, user=None, same_hosts_only=True):
    return "/admin/" if (user and user.is_staff) else "/portal/"
