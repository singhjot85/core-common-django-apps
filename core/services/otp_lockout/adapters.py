"""
Log adapter templates for OTP/auth lockout and unlock events.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.otp_lockout.contracts import (
    LockoutAttemptInput,
    LockoutAttemptOutput,
    UnlockInput,
    UnlockOutput,
)

LOGGER = logging.getLogger(__name__)


class OTPLockoutServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for lockout attempt tracking and unlock hooks.

    Exposes ``record_failed_attempt``, ``record_lockout_triggered``, and
    ``record_account_unlocked`` before delegating to ``_record``.
    """

    def record(
        self,
        event: str,
        input_data: LockoutAttemptInput | UnlockInput,
        output_data: LockoutAttemptOutput | UnlockOutput,
        **kwargs: Any,
    ) -> Any:
        """Route lockout lifecycle event to the matching handler."""
        if event == "account_unlocked":
            return self.record_account_unlocked(input_data, output_data, **kwargs)
        if event == "lockout_triggered":
            return self.record_lockout_triggered(input_data, output_data, **kwargs)
        return self.record_failed_attempt(input_data, output_data, **kwargs)

    def record_failed_attempt(
        self,
        input_data: LockoutAttemptInput,
        output_data: LockoutAttemptOutput,
        **kwargs: Any,
    ) -> Any:
        """Record an incremental failed attempt prior to lockout."""
        return self._record("failed_attempt", input_data, output_data, **kwargs)

    def record_lockout_triggered(
        self,
        input_data: LockoutAttemptInput,
        output_data: LockoutAttemptOutput,
        **kwargs: Any,
    ) -> Any:
        """Record lockout activation (apps typically dispatch unlock links here)."""
        return self._record("lockout_triggered", input_data, output_data, **kwargs)

    def record_account_unlocked(
        self,
        input_data: UnlockInput,
        output_data: UnlockOutput,
        **kwargs: Any,
    ) -> Any:
        """Record successful unlock verification."""
        return self._record("account_unlocked", input_data, output_data, **kwargs)

    @abc.abstractmethod
    def _record(
        self,
        event: str,
        input_data: LockoutAttemptInput | UnlockInput,
        output_data: LockoutAttemptOutput | UnlockOutput,
        **kwargs: Any,
    ) -> Any:
        """Persist or emit an audit/action hook for a lockout event."""
        raise NotImplementedError


class LoggingOTPLockoutServiceLogAdapter(OTPLockoutServiceLogAdapter):
    """
    Default lockout log adapter emitting structured application logs.
    """

    def _record(
        self,
        event: str,
        input_data: LockoutAttemptInput | UnlockInput,
        output_data: LockoutAttemptOutput | UnlockOutput,
        **kwargs: Any,
    ) -> None:
        if event == "lockout_triggered":
            LOGGER.warning(
                "[OTPLockoutService] Lockout triggered identifier=%s record_pk=%s",
                input_data.identifier,
                getattr(output_data, "locked_record_pk", None),
            )
        elif event == "account_unlocked":
            LOGGER.info(
                "[OTPLockoutService] Target unlocked record_pk=%s",
                getattr(output_data, "unlocked_record_pk", None),
            )
        else:
            LOGGER.info(
                "[OTPLockoutService] Failed attempt identifier=%s remaining=%s",
                input_data.identifier,
                getattr(output_data, "remaining_attempts", None),
            )
