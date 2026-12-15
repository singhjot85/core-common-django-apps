"""
Base view classes and template helper utilities.

Provides ``CoreTemplateView`` with opt-in, lazy context injection for API action
URLs, social SSO links, branding, routing, request-level i18n, and localized labels,
plus ``SetLanguageView`` and ``get_auth_redirect_url``.
"""

import json
import typing

from django.conf import settings
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic.base import TemplateView

from core.utils.views.labels import LabelDict, get_current_ui_language, resolve_labels


def _safe_reverse(viewname: str, fallback: str) -> str:
    """
    Safely reverse a URL name or return a fallback path if resolution fails.

    Args:
        viewname (str): Django URL pattern name.
        fallback (str): Fallback URL string.

    Returns:
        str: Reversed URL string or fallback.
    """
    try:
        return reverse(viewname)
    except NoReverseMatch:
        return fallback


def _get_supported_languages() -> list[tuple[str, str]]:
    """
    Return configured ``SUPPORTED_LANGUAGES`` as ``(code, label)`` pairs.
    """
    raw = getattr(settings, "SUPPORTED_LANGUAGES", [("en", "English")])
    normalized = []
    for item in raw:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            normalized.append((str(item[0]), str(item[1])))
        else:
            normalized.append((str(item), str(item)))
    return normalized


def _get_supported_language_codes() -> set[str]:
    """
    Return the set of supported ISO language codes.
    """
    return {code for code, _ in _get_supported_languages()}


def is_safe_redirect_url(
    request: typing.Any,
    target: str,
    *,
    same_hosts_only: bool = True,
) -> bool:
    """
    Return True if ``target`` is a safe redirect URL for ``request``.

    Args:
        request (Any): Incoming Django or DRF request.
        target (str): Candidate redirect URL.
        same_hosts_only (bool, optional): Restrict redirects to the current request host.
            When False, falls back to ``settings.ALLOWED_HOSTS``. Defaults to True.

    Returns:
        bool: True when ``target`` passes host and scheme validation.
    """
    if not target:
        return False

    if same_hosts_only:
        allowed_hosts = {request.get_host()} if hasattr(request, "get_host") else None
    else:
        allowed_hosts = set(getattr(settings, "ALLOWED_HOSTS", [])) or None

    require_https = request.is_secure() if hasattr(request, "is_secure") else False
    return url_has_allowed_host_and_scheme(
        url=target,
        allowed_hosts=allowed_hosts,
        require_https=require_https,
    )


def _get_next_from_request(request: typing.Any) -> str | None:
    """
    Extract a ``next`` redirect candidate from DRF data, POST form, JSON body, or query params.
    """
    target_candidate = None
    if hasattr(request, "data") and isinstance(request.data, dict):
        target_candidate = request.data.get("next")
    elif hasattr(request, "POST") and request.POST.get("next"):
        target_candidate = request.POST.get("next")
    elif getattr(request, "body", None):
        try:
            payload = json.loads(request.body)
            if isinstance(payload, dict):
                target_candidate = payload.get("next")
        except Exception:
            target_candidate = None

    if not target_candidate and hasattr(request, "GET"):
        target_candidate = request.GET.get("next")

    if target_candidate and isinstance(target_candidate, str):
        return target_candidate.strip() or None
    return None


def get_auth_redirect_url(
    request: typing.Any,
    *,
    same_hosts_only: bool = True,
    user: typing.Any = None,
) -> str:
    """
    Resolve post-authentication redirect destination URL safely.

    Checks ``next`` via ``_get_next_from_request(request)``, verifying that the target
    is a safe URL to prevent open redirects. Falls back to ``LOGIN_REDIRECT_URL``
    or ``"/"``.

    Args:
        request (Any): The incoming DRF or Django HTTP request.
        same_hosts_only (bool, optional): Restrict redirects to the current request host.
            Defaults to True.
        user (Any, optional): Authenticated user (accepted for resolver signature compatibility).

    Returns:
        str: Validated, safe redirect path string.
    """
    fallback = str(getattr(settings, "LOGIN_REDIRECT_URL", "/") or "/")
    target = _get_next_from_request(request)

    if target and is_safe_redirect_url(
        request, target, same_hosts_only=same_hosts_only
    ):
        return target

    return fallback


class CoreTemplateContextMixin:
    """
    Mixin providing opt-in, lazy context injection for server-rendered UI templates.

    All optional context sections are disabled by default (``False``) so subclasses
    only pay for and expose the context they explicitly enable.
    """

    template_label_interface_type: str = "users_template_label"
    labels: dict | None = None

    # Opt-in context flags (all False by default; subclasses enable what they need)
    include_url_actions: bool = False
    include_otp_actions: bool = False
    include_social_urls: bool = False
    include_branding: bool = False
    branding_assets: tuple[str, ...] = ()
    branding_asset_fallbacks: dict[str, str] = {}
    include_auth_routes: bool = False
    include_legal_routes: bool = False
    include_redirect_url: bool = False
    include_language_context: bool = False
    include_labels: bool = False

    def _resolve_language(self) -> tuple[str, bool]:
        """
        Resolve active UI language from ``?lang=``, cookie, or ``LANGUAGE_CODE``.
        """
        request = getattr(self, "request", None)
        supported_codes = _get_supported_language_codes()

        if request is not None:
            query_lang = (request.GET.get("lang") or "").strip()
            if query_lang and query_lang in supported_codes:
                return query_lang, True

            cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")
            cookie_lang = (request.COOKIES.get(cookie_name) or "").strip()
            if cookie_lang and cookie_lang in supported_codes:
                return cookie_lang, False

        return get_current_ui_language(), False

    @property
    def language(self) -> str:
        """
        Active UI language code for the current request.
        """
        lang, _ = self._resolve_language()
        return lang

    def get_url_actions(self) -> dict[str, str]:
        """
        Lazily build default password and recovery API action URLs.
        """
        return {
            "login_action": _safe_reverse(
                "auth-password-login", "/api/users/v1/auth/password/login/"
            ),
            "signup_action": _safe_reverse(
                "auth-password-signup", "/api/users/v1/auth/password/signup/"
            ),
            "forgot_password_action": _safe_reverse(
                "password-reset", "/api/users/v1/auth/password/reset/"
            ),
        }

    def get_otp_actions(self) -> dict[str, str]:
        """
        Lazily build OTP send, login, and signup API action URLs.
        """
        return {
            "otp_login_phone_action": _safe_reverse(
                "auth-otp-sms-login", "/api/users/v1/auth/otp/sms/login/"
            ),
            "otp_signup_phone_action": _safe_reverse(
                "auth-otp-sms-signup", "/api/users/v1/auth/otp/sms/signup/"
            ),
            "otp_send_phone_action": _safe_reverse(
                "auth-otp-sms-send", "/api/users/v1/auth/otp/sms/send/"
            ),
            "otp_login_email_action": _safe_reverse(
                "auth-otp-email-login", "/api/users/v1/auth/otp/email/login/"
            ),
            "otp_signup_email_action": _safe_reverse(
                "auth-otp-email-signup", "/api/users/v1/auth/otp/email/signup/"
            ),
            "otp_send_email_action": _safe_reverse(
                "auth-otp-email-send", "/api/users/v1/auth/otp/email/send/"
            ),
            "otp_send_action": _safe_reverse(
                "auth-otp-sms-send", "/api/users/v1/auth/otp/sms/send/"
            ),
            "otp_verify_action": _safe_reverse(
                "auth-otp-sms-login", "/api/users/v1/auth/otp/sms/login/"
            ),
        }

    def get_social_urls(self) -> dict[str, str]:
        """
        Lazily build social SSO endpoint URLs.
        """
        return {
            "sso_google_url": _safe_reverse(
                "social-google-login", "/api/users/v1/auth/social/google/"
            ),
            "sso_apple_url": "#apple",
            "sso_meta_url": "#meta",
        }

    def get_branding_context(self) -> dict[str, typing.Any]:
        """
        Lazily build project branding metadata, ``branding_details``, and requested asset URLs.
        """
        copyright_text = getattr(settings, "COPYRIGHT_TEXT", None)
        branding_details: dict[str, typing.Any] = {}
        slot_urls: dict[str, str] = {}
        tenant = getattr(getattr(self, "request", None), "tenant", None)

        if tenant is not None and getattr(tenant, "pk", None) is not None:
            from core.apps.tenants import (  # noqa: PLC0415
                get_tenant_branding_asset_model,
                get_tenant_branding_model,
            )

            TenantBranding = get_tenant_branding_model()
            branding = (
                TenantBranding.available_objects.filter(tenant=tenant)
                .only("details")
                .first()
            )
            if branding and isinstance(branding.details, dict):
                branding_details = dict(branding.details)
                copyright_text = (
                    branding_details.get("copyright_text") or copyright_text
                )

            if self.branding_assets:
                TenantBrandingAsset = get_tenant_branding_asset_model()
                assets = TenantBrandingAsset.available_objects.filter(
                    branding__tenant=tenant,
                    slot__in=self.branding_assets,
                ).only("slot", "file")
                slot_urls = {
                    asset.slot: asset.file.url for asset in assets if asset.file
                }

        context: dict[str, typing.Any] = {
            "PROJECT_LABEL": getattr(settings, "PROJECT_LABEL", "[Project Label]"),
            "copyright_text": copyright_text,
            "branding_details": branding_details,
        }
        for key, value in branding_details.items():
            context.setdefault(key, value)

        for slot in self.branding_assets:
            context[f"{slot}_url"] = slot_urls.get(
                slot, self.branding_asset_fallbacks.get(slot)
            )

        return context

    def get_auth_routes(self) -> dict[str, str]:
        """
        Lazily build UI authentication page routes.
        """
        return {
            "login_url": _safe_reverse("ui-login", "/#/login/"),
            "signup_url": _safe_reverse("ui-signup", "/#/signup/"),
            "forgot_password_url": _safe_reverse(
                "ui-forgot-password", "/#/forgot-password/"
            ),
            "logout_url": _safe_reverse("ui-logout", "/logout/"),
        }

    def get_legal_routes(self) -> dict[str, str]:
        """
        Lazily build legal and status page links.
        """
        return {
            "privacy_url": getattr(settings, "PRIVACY_URL", "#privacy"),
            "terms_url": getattr(settings, "TERMS_URL", "#terms"),
            "status_url": getattr(settings, "STATUS_URL", "#status"),
        }

    def get_redirect_context(self) -> dict[str, str]:
        """
        Lazily resolve ``landing_page_url`` and validated ``redirect_url``.
        """
        landing_page_url = str(getattr(settings, "LOGIN_REDIRECT_URL", "/") or "/")
        request = getattr(self, "request", None)
        redirect_url = (
            get_auth_redirect_url(request) if request is not None else landing_page_url
        )
        return {
            "landing_page_url": landing_page_url,
            "redirect_url": redirect_url,
        }

    def get_language_context(self) -> dict[str, typing.Any]:
        """
        Lazily build ``current_lang``, ``supported_languages``, and ``set_language_url``.
        """
        return {
            "current_lang": self.language,
            "supported_languages": _get_supported_languages(),
            "set_language_url": _safe_reverse("set-language", "/set-language/"),
        }

    def get_labels_context(self, context: dict[str, typing.Any]) -> LabelDict:
        """
        Lazily resolve localized UI labels for the active language.
        """
        backend_labels = context.get("labels") or self.labels
        return resolve_labels(
            backend_labels=backend_labels,
            interface_type=self.template_label_interface_type,
            language=context.get("current_lang") or self.language,
        )

    @staticmethod
    def _set_context_defaults(
        context: dict[str, typing.Any],
        defaults: dict[str, typing.Any],
    ) -> None:
        """
        Populate ``context`` with key/value pairs from ``defaults`` without overwriting existing keys.
        """
        for key, val in defaults.items():
            context.setdefault(key, val)

    def add_url_context(self, context: dict[str, typing.Any]) -> None:
        """
        Inject password, OTP, and social SSO endpoints when enabled.
        """
        if self.include_url_actions:
            self._set_context_defaults(context, self.get_url_actions())

        if self.include_otp_actions:
            self._set_context_defaults(context, self.get_otp_actions())

        if self.include_social_urls:
            self._set_context_defaults(context, self.get_social_urls())

    def add_branding_context(self, context: dict[str, typing.Any]) -> None:
        """
        Inject branding metadata when ``include_branding`` is True.
        """
        if self.include_branding:
            self._set_context_defaults(context, self.get_branding_context())

    def add_routing_context(self, context: dict[str, typing.Any]) -> None:
        """
        Inject enabled routing contexts (auth routes, legal routes, redirect URL).
        """
        if self.include_auth_routes:
            self._set_context_defaults(context, self.get_auth_routes())

        if self.include_legal_routes:
            self._set_context_defaults(context, self.get_legal_routes())

        if self.include_redirect_url:
            self._set_context_defaults(context, self.get_redirect_context())

    def add_language_context(self, context: dict[str, typing.Any]) -> None:
        """
        Inject language-switching context when ``include_language_context`` is True.
        """
        if self.include_language_context:
            self._set_context_defaults(context, self.get_language_context())

    def add_labels_context(self, context: dict[str, typing.Any]) -> None:
        """
        Inject localized template labels when ``include_labels`` is True.
        """
        if self.include_labels:
            context["labels"] = self.get_labels_context(context)

    def get_context_data(self, **kwargs):
        """
        Assemble template context from opt-in lazy context builders.

        Args:
            **kwargs: Additional keyword arguments passed from the dispatcher.

        Returns:
            dict: Enriched template context dictionary.
        """
        context = super().get_context_data(**kwargs)

        self.add_url_context(context)
        self.add_branding_context(context)
        self.add_routing_context(context)
        self.add_language_context(context)
        self.add_labels_context(context)

        return context


class CoreTemplateView(CoreTemplateContextMixin, TemplateView):
    """
    Base TemplateView combining ``CoreTemplateContextMixin`` with ``TemplateView``
    and request-level language cookie persistence.
    """

    template_name = None

    def render_to_response(self, context, **response_kwargs):
        """
        Render the template response and persist ``?lang=`` in the language cookie.

        Args:
            context (dict): Template context dictionary.
            **response_kwargs: Keyword arguments passed to ``TemplateResponse``.

        Returns:
            HttpResponse: Rendered template response.
        """
        response = super().render_to_response(context, **response_kwargs)
        current_lang, from_query = self._resolve_language()
        if from_query:
            cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")
            response.set_cookie(
                cookie_name,
                current_lang,
                httponly=False,
                samesite="Lax",
                path="/",
            )
        return response


class SetLanguageView(View):
    """
    Switch the active UI language via ``GET`` or ``POST`` and persist it in cookies.

    Validates ``lang`` against ``SUPPORTED_LANGUAGES`` and redirects safely to
    ``next``, ``HTTP_REFERER``, or ``"/"``.
    """

    def _handle(self, request):
        lang = (request.POST.get("lang") or request.GET.get("lang") or "").strip()
        next_candidate = (
            request.POST.get("next")
            or request.GET.get("next")
            or request.META.get("HTTP_REFERER")
            or ""
        ).strip()

        target = (
            next_candidate
            if next_candidate and is_safe_redirect_url(request, next_candidate)
            else "/"
        )
        response = redirect(target)

        if lang in _get_supported_language_codes():
            cookie_name = getattr(settings, "LANGUAGE_COOKIE_NAME", "django_language")
            response.set_cookie(
                cookie_name,
                lang,
                httponly=False,
                samesite="Lax",
                path="/",
            )
            user = getattr(request, "user", None)
            if user is not None and getattr(user, "is_authenticated", False):
                from core.apps.users import (  # noqa: PLC0415
                    app_settings as users_app_settings,
                )

                adapter_cls = users_app_settings.CUSTOMER_ADAPTER
                if adapter_cls is not None:
                    adapter_cls().set_preference(user, "language", lang)

        return response

    def get(self, request, *args, **kwargs):
        """
        Handle ``GET`` language switch requests.
        """
        return self._handle(request)

    def post(self, request, *args, **kwargs):
        """
        Handle ``POST`` language switch requests.
        """
        return self._handle(request)
