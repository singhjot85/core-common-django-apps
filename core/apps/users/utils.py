"""
Utility functions for the Users application.

Provides domain-specific OTP and lockout helpers bridging ``core.services.otp``
with ``core.apps.communications`` template delivery and ``AUTH_USER_MODEL`` state.
"""

import typing
from hashlib import sha256

from django.conf import settings
from django.contrib.sessions.models import Session
from django.utils import timezone
from phonenumber_field.phonenumber import to_python
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)

from core.apps.communications.utils import send_email, send_sms
from core.apps.scheduling.utils import queue_task
from core.apps.users import app_settings, get_user_model
from core.apps.users.constants import OTPChannelChoices
from core.services.auth_lockout import (
    AuthLockoutAttemptInput,
    AuthUnlockInput,
    get_auth_lockout_service,
)

OTP_NAMESPACE = "users_otp"
LOCKOUT_NAMESPACE = "auth"


def _find_user_by_identifier(identifier: str):
    """
    Locate a user by username, email (case-insensitive), or phone number.
    """
    User = get_user_model()
    clean_id = identifier.strip()
    for lookup in ("username__iexact", "email__iexact", "phone_number"):
        user = User.objects.filter(**{lookup: clean_id}).first()
        if user is not None:
            return user
    return None


def revoke_user_sessions(user) -> None:
    """
    Revoke all active Django sessions and SimpleJWT refresh tokens for ``user``.

    Side effects:
    - Deletes non-expired ``Session`` records whose ``_auth_user_id`` matches ``user.pk``.
    - Blacklists all ``OutstandingToken`` rows belonging to ``user``.
    """
    target_uid = str(user.pk)
    active_sessions = Session.objects.filter(expire_date__gte=timezone.now())
    session_keys_to_delete = [
        session.session_key
        for session in active_sessions.iterator()
        if session.get_decoded().get("_auth_user_id") == target_uid
    ]
    if session_keys_to_delete:
        Session.objects.filter(session_key__in=session_keys_to_delete).delete()

    for token in OutstandingToken.objects.filter(user=user).iterator():
        BlacklistedToken.objects.get_or_create(token=token)


def lock_user_account(
    identifier: str,
    unlock_token: str,
    reference_id: str,
    **kwargs: typing.Any,
) -> dict[str, typing.Any]:
    """
    Deactivate the matching user account and revoke all active sessions/tokens.

    Returns user metadata merged into ``delivery_data`` for the unlock email.

    Side effects:
    - Sets ``user.is_active = False`` in the database when a matching user exists.
    - Deletes active Django sessions and blacklists outstanding JWT refresh tokens.
    """
    user = _find_user_by_identifier(identifier)
    if user is None:
        return {}
    user.is_active = False
    user.save(update_fields=["is_active"])
    revoke_user_sessions(user)
    return {
        "user_id": str(user.pk),
        "recipient_email": user.email,
    }


def unlock_user_account_record(
    identifier: str,
    reference_id: str,
    **kwargs: typing.Any,
) -> None:
    """
    Reactivate the matching user account and clear alternate identifier cache keys.

    Side effects:
    - Sets ``user.is_active = True`` in the database when a matching user exists.
    - Clears cached lockout/attempt keys for ``username``, ``email``, and
      ``phone_number``.
    """
    user = _find_user_by_identifier(identifier)
    if user is None:
        return
    user.is_active = True
    user.save(update_fields=["is_active"])

    lockout_service = get_auth_lockout_service()
    for field_name in ("username", "email", "phone_number"):
        raw_val = getattr(user, field_name, None)
        if raw_val:
            val = raw_val.as_e164 if hasattr(raw_val, "as_e164") else str(raw_val)
            lockout_service.clear_attempts(val, namespace=LOCKOUT_NAMESPACE)


def deliver_otp(
    *,
    code: str,
    identifier: str,
    channel: str,
    template_key: str,
    expiry_seconds: int,
    **kwargs: typing.Any,
) -> typing.Any:
    """
    Render and dispatch an OTP message through ``core.apps.communications``.

    Args:
        code (str): Generated OTP code.
        identifier (str): Normalized recipient email or phone number.
        channel (str): Delivery channel (``"email"`` or ``"phone"``).
        template_key (str): Communications template ``interface_type``.
        expiry_seconds (int): OTP expiration TTL in seconds.

    Returns:
        EmailOutput | SMSOutput: Delivery result from communications helper.

    Raises:
        ValueError: ``channel`` is not ``"email"`` or ``"phone"``.
    """
    context = {
        "code": code,
        "expiry_minutes": expiry_seconds // 60,
    }
    if channel == OTPChannelChoices.EMAIL:
        return send_email(identifier, template_key, context)
    if channel == OTPChannelChoices.PHONE:
        return send_sms(identifier, template_key, context)
    raise ValueError(f"Unsupported OTP channel: {channel}")


def deliver_account_unlock_email(
    *,
    unlock_token: str,
    template_key: str,
    user_id: str | None = None,
    recipient_email: str | None = None,
    **kwargs: typing.Any,
) -> None:
    """
    Queue the asynchronous account unlock email task after lockout.

    Side effects:
    - Queues ``core.apps.users.tasks.send_account_unlock_email_task`` via
      ``queue_task()`` with a token-hash idempotency key.
    """
    if not user_id:
        return
    queue_task(
        "core.apps.users.tasks.send_account_unlock_email_task",
        user_id=user_id,
        token=unlock_token,
        recipient_email=recipient_email,
        template_key=template_key,
        idempotency_key=sha256(unlock_token.encode()).hexdigest(),
        on_commit=True,
    )


def get_otp_template_key(channel: str) -> str:
    """
    Return the configured communications template key for sending an OTP.
    """
    if channel == OTPChannelChoices.EMAIL:
        return app_settings.OTP_EMAIL_SEND_TEMPLATE_KEY
    if channel == OTPChannelChoices.PHONE:
        return app_settings.OTP_SMS_SEND_TEMPLATE_KEY
    raise ValueError(f"Unsupported OTP channel: {channel}")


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
    return get_auth_lockout_service().is_locked(identifier, namespace=LOCKOUT_NAMESPACE)


def record_user_failed_attempt(identifier: typing.Any) -> tuple[int, bool]:
    """
    Record a failed password-login attempt and trigger user lockout if exhausted.

    Uses ``AuthLockoutService`` rather than ``LockoutOTPService`` so password
    failures stay isolated from ``users.otplog``.
    """
    output = get_auth_lockout_service().record_failed_attempt(
        AuthLockoutAttemptInput(
            identifier=str(identifier or ""),
            namespace=LOCKOUT_NAMESPACE,
            max_attempts=app_settings.OTP_MAX_ATTEMPTS,
            attempt_timeout=app_settings.OTP_EXPIRY_SECONDS,
            lockout_timeout=app_settings.LOCKOUT_TOKEN_TIMEOUT,
        ),
        log_key=None,
        on_lock=lock_user_account,
        deliver=True,
        delivery_callable=deliver_account_unlock_email,
        delivery_kwargs={
            "template_key": app_settings.ACCOUNT_UNLOCK_EMAIL_TEMPLATE_KEY,
        },
    )
    return output.remaining_attempts, output.is_locked


def clear_user_attempts(identifier: typing.Any) -> None:
    """
    Clear failed attempt counters and lockout cache state for an identifier.
    """
    get_auth_lockout_service().clear_attempts(identifier, namespace=LOCKOUT_NAMESPACE)


def unlock_user_account(token: str) -> tuple[bool, str]:
    """
    Verify a one-time unlock token and reactivate the locked user account.
    """
    output = get_auth_lockout_service().verify_and_unlock(
        AuthUnlockInput(
            token=token,
            namespace=LOCKOUT_NAMESPACE,
        ),
        log_key=None,
        on_unlock=unlock_user_account_record,
    )
    return output.success, output.message


def get_unlock_url(token: str) -> str:
    """
    Build the frontend account unlock URL for a one-time token.
    """
    frontend_url = settings.FRONTEND_URL.rstrip("/")
    return f"{frontend_url}/auth/unlock/?token={token}"
