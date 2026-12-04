"""
Utility functions for the Users application.

Provides post-authentication redirect destination resolution as well as
domain-specific OTP and lockout helpers bridging ``core.services.otp`` and
``core.services.otp_lockout``.
"""

import json
import typing

from django.conf import settings
from django.utils.http import url_has_allowed_host_and_scheme
from phonenumber_field.phonenumber import to_python

from core.apps.users import app_settings, get_user_model
from core.apps.users.adapters import UsersOTPLockoutLogAdapter
from core.apps.users.constants import OTPChannelChoices
from core.services import get_otp_lockout_service

OTP_NAMESPACE = "users_otp"
LOCKOUT_NAMESPACE = "auth"


def get_auth_redirect_url(request: typing.Any) -> str:
    """
    Resolve post-authentication redirect destination URL safely.

    Checks ``next`` in request payload and query params, verifying that the target
    is a safe in-app URL to prevent open redirects.
    Falls back to LOGIN_REDIRECT_URL or root ("/").

    Args:
        request: The incoming DRF or Django HTTP request.

    Returns:
        str: Validated, safe redirect path string.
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

    fallback = getattr(settings, "LOGIN_REDIRECT_URL", "/")

    if target_candidate and isinstance(target_candidate, str):
        target = target_candidate.strip()
        if target:
            if app_settings.ONLY_ALLOW_IN_APP_REDIRECTS:
                allowed_hosts = (
                    {request.get_host()} if hasattr(request, "get_host") else None
                )
            else:
                allowed_hosts = set(getattr(settings, "ALLOWED_HOSTS", [])) or None

            require_https = (
                request.is_secure() if hasattr(request, "is_secure") else False
            )
            if url_has_allowed_host_and_scheme(
                url=target,
                allowed_hosts=allowed_hosts,
                require_https=require_https,
            ):
                return target

    return str(fallback)


def build_user_lockout_target():
    """
    Build the target spec describing ``AUTH_USER_MODEL`` for ``OTPLockoutService``.
    """
    lockout_service = get_otp_lockout_service()
    return lockout_service.TARGET_SPEC_CONTRACT(
        model_name=settings.AUTH_USER_MODEL,
        lookup_fields=("username__iexact", "email__iexact", "phone_number"),
        lock_field="is_active",
        lock_value=False,
        unlock_value=True,
        identifier_fields=("username", "email", "phone_number"),
        email_field="email",
    )


def check_user_exists_for_otp(identifier: str, channel: str) -> bool:
    """
    Verify whether a user exists for the normalized email or phone identifier.
    """
    User = get_user_model()
    clean_id = identifier.strip()
    if channel == OTPChannelChoices.EMAIL:
        return User.objects.filter(email__iexact=clean_id).exists()
    phone = to_python(clean_id)
    target_phone = phone.as_e164 if (phone and phone.is_valid()) else clean_id
    return User.objects.filter(phone_number=target_phone).exists()


def is_user_locked(identifier: typing.Any) -> bool:
    """
    Check whether an authentication identifier is currently locked out.
    """
    return get_otp_lockout_service().is_locked(identifier, namespace=LOCKOUT_NAMESPACE)


def record_user_failed_attempt(identifier: typing.Any) -> tuple[int, bool]:
    """
    Record a failed login/OTP attempt and trigger user lockout if threshold reached.
    """
    lockout_service = get_otp_lockout_service()
    output = lockout_service.record_failed_attempt(
        lockout_service.ATTEMPT_INPUT_CONTRACT(
            identifier=str(identifier or ""),
            namespace=LOCKOUT_NAMESPACE,
            max_attempts=getattr(app_settings, "OTP_MAX_ATTEMPTS", 5),
            attempt_timeout=getattr(app_settings, "OTP_EXPIRY_SECONDS", 300),
            lockout_timeout=getattr(app_settings, "LOCKOUT_TOKEN_TIMEOUT", 86400),
            target=build_user_lockout_target(),
            otp_namespace=OTP_NAMESPACE,
        ),
        log_adapter=UsersOTPLockoutLogAdapter(),
    )
    return output.remaining_attempts, output.is_locked


def clear_user_attempts(identifier: typing.Any) -> None:
    """
    Clear failed attempt counters and lockout cache state for an identifier.
    """
    get_otp_lockout_service().clear_attempts(identifier, namespace=LOCKOUT_NAMESPACE)


def unlock_user_account(token: str) -> tuple[bool, str]:
    """
    Verify a one-time unlock token and reactivate the locked user account.
    """
    lockout_service = get_otp_lockout_service()
    output = lockout_service.verify_and_unlock(
        lockout_service.UNLOCK_INPUT_CONTRACT(
            token=token,
            target=build_user_lockout_target(),
            namespace=LOCKOUT_NAMESPACE,
        ),
        log_adapter=UsersOTPLockoutLogAdapter(),
    )
    return output.success, output.message
