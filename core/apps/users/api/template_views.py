"""
Template views for User Authentication, Registration, Logout, and Password Recovery.

These views render the unified Jinja2 ``authenticated_view.jinja`` template
with context tailored to each user flow (Sign In, Create Account, Password Reset),
and provide ``LogoutView`` for session and JWT cookie cleanup.
"""

import logging
import typing
from urllib.parse import urlparse

from django.contrib.auth import logout as auth_logout
from django.shortcuts import redirect
from django.views import View

from core.apps.users import app_settings
from core.config.middlewares.jwt_cookie_auth import JWTCookieAuthenticationMiddleware
from core.utils.views import CoreTemplateView
from core.utils.views.template import _safe_reverse, is_safe_redirect_url

LOGGER = logging.getLogger(__name__)


class BaseAuthTemplateView(CoreTemplateView):
    """
    Base TemplateView for authentication-related server-rendered views.

    Supplies settings-driven configuration, action endpoints, SSO links,
    and brand metadata to ``core/views/auth_view.jinja``.
    """

    template_name = "core/views/auth_view.jinja"
    initial_tab: str = "signin"
    initial_method: str = "password"
    auth_mode: str = "all"
    redirect_authenticated_user: bool = True

    include_branding = True
    branding_assets = ("brand_logo", "favicon", "auth_hero")
    branding_asset_fallbacks = {
        "brand_logo": "/defaults/brand-logo.svg",
        "favicon": "/defaults/favicon.svg",
        "auth_hero": "/defaults/auth-hero.svg",
    }
    include_auth_routes = True
    include_legal_routes = True
    include_redirect_url = True
    include_language_context = True
    include_labels = True

    @property
    def include_url_actions(self) -> bool:
        """
        Enable password/recovery action URLs when password login is enabled.
        """
        return bool(app_settings.ENABLE_PASSWORD_LOGIN)

    @property
    def include_otp_actions(self) -> bool:
        """
        Enable OTP action URLs when OTP login is enabled.
        """
        return bool(app_settings.ENABLE_OTP_LOGIN)

    @property
    def include_social_urls(self) -> bool:
        """
        Enable social SSO URLs when social login is enabled.
        """
        return bool(app_settings.ENABLE_SOCIAL_LOGIN)

    def dispatch(self, request, *args, **kwargs):
        """
        Redirect already-authenticated users when ``redirect_authenticated_user`` is True.

        Validates the redirect target via ``get_auth_redirect_url`` to prevent open redirects.
        """
        if (
            self.redirect_authenticated_user
            and getattr(request, "user", None)
            and request.user.is_authenticated
        ):
            redirect_url = app_settings.AUTH_REDIRECT_RESOLVER(
                request,
                user=request.user,
                same_hosts_only=app_settings.ONLY_ALLOW_IN_APP_REDIRECTS,
            )
            if (urlparse(redirect_url).path or "/") != request.path:
                return redirect(redirect_url)

        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs: typing.Any) -> dict[str, typing.Any]:
        """
        Assemble template context for the authentication gateway.

        Derives ``auth_mode`` and ``initial_method`` from ``ENABLE_PASSWORD_LOGIN``
        and ``ENABLE_OTP_LOGIN`` settings.

        Args:
            **kwargs: Keyword arguments passed to ``get_context_data``.

        Returns:
            dict[str, Any]: Template context dictionary.
        """
        context: dict = super().get_context_data(**kwargs)

        auth_mode = self.auth_mode
        initial_method = self.initial_method
        if (
            auth_mode == "all"
            and not app_settings.ENABLE_PASSWORD_LOGIN
            and app_settings.ENABLE_OTP_LOGIN
        ):
            auth_mode = "otp_only"
            initial_method = "otp"

        context.setdefault("initial_tab", self.initial_tab)
        context.setdefault("initial_method", initial_method)
        context.setdefault("is_login_view", True)
        context.setdefault("auth_mode", auth_mode)

        return context


class LoginView(BaseAuthTemplateView):
    """
    Template view serving the user sign-in flow (Password and OTP).
    """

    initial_tab = "signin"
    initial_method = "password"


class SignupView(BaseAuthTemplateView):
    """
    Template view serving the organization / user account provisioning flow.
    """

    initial_tab = "signup"
    initial_method = "password"


class RegisterView(SignupView):
    """
    Semantic alias for ``SignupView`` for registration endpoints.
    """

    pass


class ForgotPasswordView(BaseAuthTemplateView):
    """
    Template view serving the password recovery / credential reset flow.
    """

    initial_tab = "signin"
    initial_method = "password"
    redirect_authenticated_user = False

    def get_context_data(self, **kwargs: typing.Any) -> dict[str, typing.Any]:
        """
        Assemble template context with password reset display flag.

        Args:
            **kwargs: Keyword arguments passed to ``get_context_data``.

        Returns:
            dict[str, Any]: Template context dictionary with ``show_forgot_password=True``.
        """
        context = super().get_context_data(**kwargs)
        context["show_forgot_password"] = True
        return context


class LogoutView(View):
    """
    Log out the current user, clear auth/JWT cookies, and redirect safely.

    Accepts ``GET`` and ``POST`` requests, delegates JWT cookie deletion to
    ``JWTCookieAuthenticationMiddleware.clear_auth_cookies``, and redirects to
    a validated ``next`` URL or ``ui-login``.
    """

    def _handle(self, request):
        auth_logout(request)
        next_candidate = (
            request.POST.get("next") or request.GET.get("next") or ""
        ).strip()
        if next_candidate and is_safe_redirect_url(
            request,
            next_candidate,
            same_hosts_only=app_settings.ONLY_ALLOW_IN_APP_REDIRECTS,
        ):
            target = next_candidate
        else:
            target = _safe_reverse("ui-login", "/login/")

        response = redirect(target)
        return JWTCookieAuthenticationMiddleware.clear_auth_cookies(response)

    def get(self, request, *args, **kwargs):
        """
        Handle ``GET`` logout requests.
        """
        return self._handle(request)

    def post(self, request, *args, **kwargs):
        """
        Handle ``POST`` logout requests.
        """
        return self._handle(request)
