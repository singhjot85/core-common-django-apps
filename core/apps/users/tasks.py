import logging
from contextlib import nullcontext

from celery import shared_task
from django.conf import settings
from django.core.cache import cache

from core.apps.users import app_settings, get_otp_log_model, get_user_model
from core.apps.users.adapters import UsersOTPServiceLogAdapter
from core.apps.users.constants import OTPChannelChoices, OTPPurposeChoices
from core.apps.users.utils import OTP_NAMESPACE, check_user_exists_for_otp
from core.services import get_email_service, get_otp_service
from core.services.otp import OTPService

LOGGER = logging.getLogger(__name__)

OTPLog = get_otp_log_model()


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
    Asynchronous worker task to generate and dispatch OTP codes to phone or email.
    """
    LOGGER.info(
        "Executing send_otp_task for %s via %s (%s)", identifier, channel, purpose
    )

    try:
        cache_key = OTPService.cache_lock_key(identifier, namespace=OTP_NAMESPACE)
        # TODO: Implement custom LocalMemCache backend for tests, and then avoid this nullcontext(...)
        lock = cache.lock(cache_key) if hasattr(cache, "lock") else nullcontext()
        with lock:
            otp_service = get_otp_service()
            otp_service.send_otp(
                otp_service.SEND_INPUT_CONTRACT(
                    identifier=identifier,
                    channel=channel,
                    purpose=purpose,
                    namespace=OTP_NAMESPACE,
                    length=app_settings.OTP_LENGTH,
                    expiry_seconds=app_settings.OTP_EXPIRY_SECONDS,
                    max_attempts=app_settings.OTP_MAX_ATTEMPTS,
                ),
                existence_checker=check_user_exists_for_otp,
                sms_backend_class=app_settings.SMS_BACKEND,
                default_from_email=getattr(settings, "DEFAULT_FROM_EMAIL", ""),
                log_adapter=UsersOTPServiceLogAdapter(),
            )
    except Exception as exc:
        LOGGER.error("Error in send_otp_task for %s: %s", identifier, exc, exc_info=exc)
        raise self.retry(exc=exc) from exc

    return f"OTP sent successfully to {identifier} via {channel} ({purpose})"


@shared_task(
    bind=True,
    name="core.apps.users.tasks.create_otp_log_task",
    queue=settings.CELERY_QUEUE_LIGHT,
)
def create_otp_log_task(
    self,
    identifier: str = None,
    recipient: str = "",
    channel: str = OTPChannelChoices.PHONE,
    purpose: str = OTPPurposeChoices.LOGIN,
    status: str = "",
    message: str = "",
    traceback: str = "",
):
    """
    Asynchronous worker task to create an OTP log entry in the database.
    """
    target = recipient or identifier
    LOGGER.info(
        "Executing create_otp_log_task for %s via %s (%s)", target, channel, purpose
    )
    try:
        cache_key = OTPService.cache_lock_key(target, namespace=OTP_NAMESPACE)
        # TODO: Implement custom LocalMemCache backend for tests, and then avoid this nullcontext(...)
        lock = cache.lock(cache_key) if hasattr(cache, "lock") else nullcontext()
        with lock:
            OTPLog.objects.create(
                recipient=target,
                channel=channel,
                purpose=purpose,
                status=status,
                message=message,
                traceback=traceback,
            )
    except Exception as exc:
        LOGGER.error(
            "Error in create_otp_log_task for %s: %s", target, exc, exc_info=exc
        )
        raise self.retry(exc=exc) from exc

    return f"OTP log created successfully for {target} via {channel} ({purpose})"


@shared_task(
    bind=True,
    name="core.apps.users.tasks.send_account_unlock_email_task",
    queue=settings.CELERY_QUEUE_HEAVY,
)
def send_account_unlock_email_task(
    self,
    user_id: str,
    token: str,
    recipient_email: str = None,
):
    """
    Asynchronous task to dispatch an account unlock link email via ``core.services.email``.
    """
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

        frontend_url = getattr(settings, "FRONTEND_URL", "").rstrip("/")
        unlock_url = f"{frontend_url}/auth/unlock/?token={token}"
        subject = "Action Required: Unlock Your Account"
        message = (
            f"Hello,\n\n"
            f"Your account was temporarily locked due to multiple failed authentication attempts.\n\n"
            f"To unlock your account, please click the following secure link:\n"
            f"{unlock_url}\n\n"
            f"This link is valid for 24 hours. If you did not make these attempts, please contact support.\n"
        )
        email_service = get_email_service()
        output = email_service.send(
            email_service.INPUT_CONTRACT(
                to=email,
                subject=subject,
                plain_body=message,
                from_email=getattr(
                    settings, "DEFAULT_FROM_EMAIL", "noreply@core.internal"
                ),
            ),
        )
        if not output.success:
            raise RuntimeError(output.message or "Failed to dispatch unlock email")
        return f"Unlock email sent to {email}"
    except Exception as exc:
        LOGGER.error(
            "Failed to send unlock email for user %s: %s", user_id, exc, exc_info=exc
        )
        raise self.retry(exc=exc) from exc
