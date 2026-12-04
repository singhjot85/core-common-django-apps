"""
Concrete service log adapters for the Users app.
"""

import logging
from typing import Any

from core.apps.users import get_otp_log_model
from core.apps.users.constants import OTPDeliveryStatusChoices
from core.services.otp import (
    OTPSendInput,
    OTPSendOutput,
    OTPServiceLogAdapter,
    OTPVerifyInput,
    OTPVerifyOutput,
)
from core.services.otp_lockout import (
    LockoutAttemptInput,
    LockoutAttemptOutput,
    OTPLockoutServiceLogAdapter,
    UnlockInput,
    UnlockOutput,
)
from core.utils.dates import get_local_date, get_local_datetime
from core.utils.tasks import queue_task

LOGGER = logging.getLogger(__name__)


class UsersOTPServiceLogAdapter(OTPServiceLogAdapter):
    """
    Persist OTP dispatch logs via ``create_otp_log_task`` and mark ``OTPLog`` verified.
    """

    def _record(
        self,
        event: str,
        input_data: OTPSendInput | OTPVerifyInput,
        output_data: OTPSendOutput | OTPVerifyOutput,
        **kwargs: Any,
    ) -> Any:
        if event == "otp_verified":
            return self._mark_otp_log_verified(input_data.identifier)

        status_value = (
            OTPDeliveryStatusChoices.SENT.value
            if output_data.success
            else OTPDeliveryStatusChoices.FAILED.value
        )
        return queue_task(
            "core.apps.users.tasks.create_otp_log_task",
            task_args=(input_data.identifier,),
            task_kwargs={
                "recipient": output_data.identifier or input_data.identifier.strip(),
                "channel": output_data.channel,
                "purpose": output_data.purpose,
                "status": status_value,
                "message": output_data.message,
                "traceback": output_data.traceback,
            },
            on_commit=False,
        )

    @staticmethod
    def _mark_otp_log_verified(identifier: str) -> Any:
        """
        Mark the latest SENT ``OTPLog`` from today for ``identifier`` as VERIFIED.
        """
        OTPLog = get_otp_log_model()
        clean_identifier = identifier.strip()
        try:
            otp_log = (
                OTPLog.objects.filter(
                    recipient__iexact=clean_identifier,
                    status=OTPDeliveryStatusChoices.SENT.value,
                    created__date__gte=get_local_date(),
                )
                .order_by("-created")
                .first()
            )
            if otp_log:
                otp_log.status = OTPDeliveryStatusChoices.VERIFIED.value
                otp_log.message = (
                    f"OTP verified successfully at: {get_local_datetime()}"
                )
                otp_log.save()
                return otp_log
            return None
        except Exception as exc:
            LOGGER.exception(
                "Failed to mark OTP log verified for %s: %s", clean_identifier, exc
            )
            return None


class UsersOTPLockoutLogAdapter(OTPLockoutServiceLogAdapter):
    """
    Dispatch account unlock emails via Celery when ``OTPLockoutService`` locks a user.
    """

    def _record(
        self,
        event: str,
        input_data: LockoutAttemptInput | UnlockInput,
        output_data: LockoutAttemptOutput | UnlockOutput,
        **kwargs: Any,
    ) -> Any:
        if (
            event == "lockout_triggered"
            and isinstance(output_data, LockoutAttemptOutput)
            and output_data.locked_record_pk
            and output_data.unlock_token
        ):
            return queue_task(
                "core.apps.users.tasks.send_account_unlock_email_task",
                task_kwargs={
                    "user_id": output_data.locked_record_pk,
                    "token": output_data.unlock_token,
                    "recipient_email": output_data.target_email,
                },
                on_commit=False,
            )
        return None
