"""
Console SMS backend for development and test environments.
"""

import logging
from typing import Any

from .base import BaseSMSBackend

LOGGER = logging.getLogger(__name__)


class ConsoleSMSBackend(BaseSMSBackend):
    """
    Development and testing SMS backend that outputs SMS content to logs and stdout.
    """

    def send_sms(self, to: str, message: str, **kwargs: Any) -> bool:
        """
        Log and print SMS content to stdout.

        Args:
            to (str): Recipient phone number.
            message (str): SMS payload message string.
            **kwargs (Any): Optional delivery arguments.

        Side effects:
            - Emits info log record with recipient and message payload.
            - Prints message block to stdout.

        Returns:
            bool: Always returns True.
        """
        LOGGER.info("[ConsoleSMSBackend] Sending SMS to %s: %s", to, message)
        print(  # noqa: T201
            f"\n========================================\n"
            f"[SMS to {to}]: {message}\n"
            f"========================================\n",
            flush=True,
        )
        return True
