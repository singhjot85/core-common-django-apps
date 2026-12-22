"""
Celery tasks for asynchronous OTP dispatch and account unlock emails.
"""

import logging
from contextlib import nullcontext

from celery import shared_task
from django.conf import settings
from django.core.cache import cache

from core.apps.communications.utils import send_email
from core.apps.users import app_settings, get_user_model
from core.apps.users.constants import OTPChannelChoices, OTPPurposeChoices
from core.apps.users.utils import (
    OTP_NAMESPACE,
    check_user_exists_for_otp,
    deliver_otp,
    get_otp_template_key,
    get_unlock_url,
)
from core.services.otp import (
    BaseOTPService,
    SendOTPInput,
    get_send_otp_service,
)

LOGGER = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name="core.apps.users.tasks.send_otp_task",
    queue=settings.CELERY_QUEUE_HEAVY,
)
def send_otp_task(
    self,
    identifier: str,
    channel: str = OTPChannelChoices.PHONE,
    purpose: str = OTPPurposeChoices.LOGIN,
):
    """
    Generate, cache, and dispatch an OTP code via ``SendOTPService``.

    Verifies user existence for ``purpose="login"`` before generating a code so
    domain checks stay inside ``core.apps.users``.

    Args:
        identifier (str): Recipient email address or phone number.
        channel (str, optional): Delivery channel (``"phone"`` or ``"email"``).
            Defaults to ``OTPChannelChoices.PHONE``.
        purpose (str, optional): OTP intent recorded in append-only logs.
            Defaults to ``OTPPurposeChoices.LOGIN``.

    Returns:
        str: Summary message describing the dispatched OTP.
    """
    LOGGER.info(
        "Executing send_otp_task for %s via %s (%s)", identifier, channel, purpose
    )

    try:
        cache_key = BaseOTPService.cache_key(
            identifier, namespace=OTP_NAMESPACE, suffix="lock"
        )
        # TODO: Implement custom LocalMemCache backend for tests, and then avoid this nullcontext(...)
        lock = cache.lock(cache_key) if hasattr(cache, "lock") else nullcontext()
        with lock:
            if purpose == OTPPurposeChoices.LOGIN and not check_user_exists_for_otp(
                identifier, channel
            ):
                LOGGER.warning(
                    "Skipping OTP send: no user found for identifier: %s", identifier
                )
                return f"Skipped OTP send: no user found for identifier: {identifier}"

            send_service = get_send_otp_service()
            output = send_service.send(
                SendOTPInput(
                    identifier=identifier,
                    channel=channel,
                    purpose=purpose,
                    namespace=OTP_NAMESPACE,
                    length=app_settings.OTP_LENGTH,
                    expiry_seconds=app_settings.OTP_EXPIRY_SECONDS,
                    max_attempts=app_settings.OTP_MAX_ATTEMPTS,
                    template_key=get_otp_template_key(channel),
                ),
                log_key="users.otplog",
                deliver=True,
                delivery_callable=deliver_otp,
                delivery_kwargs={
                    "channel": channel,
                    "template_key": get_otp_template_key(channel),
                    "expiry_seconds": app_settings.OTP_EXPIRY_SECONDS,
                },
            )
            if not output.success:
                raise RuntimeError(output.message or "Failed to send OTP")
    except Exception as exc:
        LOGGER.error("Error in send_otp_task for %s: %s", identifier, exc, exc_info=exc)
        raise self.retry(exc=exc) from exc

    return f"OTP sent successfully to {identifier} via {channel} ({purpose})"


@shared_task(
    bind=True,
    name="core.apps.users.tasks.send_account_unlock_email_task",
    queue=settings.CELERY_QUEUE_HEAVY,
)
def send_account_unlock_email_task(
    self,
    user_id: str,
    token: str,
    recipient_email: str | None = None,
    template_key: str | None = None,
):
    """
    Render and dispatch an account unlock email using ``core.apps.communications``.

    Args:
        user_id (str): Primary key of the locked user.
        token (str): One-time unlock token embedded in the link.
        recipient_email (str | None, optional): Target email address. Looked up
            from ``User`` when omitted.
        template_key (str | None, optional): Email template ``interface_type``.
            Defaults to ``app_settings.ACCOUNT_UNLOCK_EMAIL_TEMPLATE_KEY``.

    Returns:
        str: Summary message describing the email dispatch result.
    """
    resolved_template_key = (
        template_key or app_settings.ACCOUNT_UNLOCK_EMAIL_TEMPLATE_KEY
    )
    LOGGER.info("Executing send_account_unlock_email_task for user %s", user_id)
    try:
        email = recipient_email
        if not email:
            User = get_user_model()
            user = User.objects.filter(pk=user_id).first()
            email = user.email if user else None
        if not email:
            LOGGER.warning(
                "No email available to send unlock link for user %s", user_id
            )
            return "No recipient email available"

        output = send_email(
            email,
            resolved_template_key,
            {"unlock_url": get_unlock_url(token)},
        )
        if not output.success:
            raise RuntimeError(output.message or "Failed to dispatch unlock email")
        return f"Unlock email sent to {email}"
    except Exception as exc:
        LOGGER.error(
            "Failed to send unlock email for user %s: %s", user_id, exc, exc_info=exc
        )
        raise self.retry(exc=exc) from exc
