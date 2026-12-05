"""
Utility functions for the Users application.

Provides domain-specific OTP and lockout helpers bridging ``core.services.otp`` and
``core.services.otp_lockout``.
"""

import typing

from django.conf import settings
from phonenumber_field.phonenumber import to_python

from core.apps.users import app_settings, get_user_model
from core.apps.users.adapters import UsersOTPLockoutLogAdapter
from core.apps.users.constants import OTPChannelChoices
from core.services import get_otp_lockout_service

OTP_NAMESPACE = "users_otp"
LOCKOUT_NAMESPACE = "auth"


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
