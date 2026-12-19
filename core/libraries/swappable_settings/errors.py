"""
Exceptions and reusable DRF exception handler helper for ``core.libraries.swappable_settings``.
"""

from __future__ import annotations

import logging
import typing

from django.conf import settings
from rest_framework.response import Response

if typing.TYPE_CHECKING:
    from core.libraries.swappable_settings.lazy_objects.error_codes import (
        ErrorDefinition,
    )

LOGGER = logging.getLogger("django.request")


class AppSettingException(Exception):
    """
    Exceptions related to ``app_settings`` configuration and validation.
    """

    def __init__(self, message: str, setting_label: str | None = None, *args):
        """
        Prepend ``setting_label`` when provided.
        """
        if setting_label:
            message = f"[{setting_label}]: {message}"

        super().__init__(message, *args)


class CoreException(Exception):
    """
    Domain exception backed by an ``ErrorDefinition`` or explicit ``display_msg``.

    Formats the public message as ``"{code} - {display_msg}"`` while preserving
    ``tech_msg`` on the exception instance for internal logging / Sentry.
    """

    default_status_code: int = 400
    default_msg_setting: str = "DEFAULT_ERROR_MSG"
    default_msg_fallback: str = "An unexpected error occurred."

    def __init__(
        self,
        error_def: ErrorDefinition | None = None,
        display_msg: str = "",
        tech_msg: str = "",
        status_code: int | None = None,
        data: dict | None = None,
        extra: dict[str, typing.Any] | None = None,
    ):
        """
        Initialize ``CoreException``.

        Args:
            error_def (ErrorDefinition | None, optional): Registered ``ErrorDefinition``.
                Defaults to None.
            display_msg (str, optional): Explicit user-facing message (overrides
                ``error_def.display_msg`` when provided). Defaults to "".
            tech_msg (str, optional): Detailed internal message for logs/Sentry (overrides
                ``error_def.tech_msg`` when provided). Defaults to "".
            status_code (int | None, optional): HTTP status code for API responses.
                Defaults to ``self.default_status_code``.
            data(dict, optional): Data needed to populate string messages.
            extra (dict[str, Any] | None, optional): Additional structured metadata. Defaults to None.
        """
        default_code = getattr(settings, "DEFAULT_ERROR_CODE", "UNKWN0001")
        default_msg = getattr(
            settings, self.default_msg_setting, self.default_msg_fallback
        )

        if error_def is not None:
            self.error_code = error_def.code or default_code
            self.display_msg = display_msg or error_def.display_msg or default_msg
            self.tech_msg = tech_msg or error_def.tech_msg
        else:
            self.error_code = default_code
            self.display_msg = display_msg or default_msg
            self.tech_msg = tech_msg

        self.status_code = (
            status_code if status_code is not None else self.default_status_code
        )
        self.extra = extra or {}
        data = data or {}

        self.display_msg.format(**data)
        self.tech_msg.format(**data)

        message = (
            f"{self.error_code} - {self.display_msg}"
            if self.display_msg
            else self.error_code
        )
        super().__init__(message)


class CoreValidationException(CoreException):
    """
    Validation-oriented ``CoreException`` defaulting to HTTP 404 and ``DEFAULT_VALIDATION_ERROR_MSG``.
    """

    default_status_code: int = 404
    default_msg_setting: str = "DEFAULT_VALIDATION_ERROR_MSG"
    default_msg_fallback: str = "Validation failed."


def handle_core_exception(exc: CoreException) -> Response:
    """
    Log ``exc.tech_msg`` internally and return a safe DRF ``Response`` for ``CoreException``.

    Args:
        exc (CoreException): Raised ``CoreException`` instance.

    Returns:
        Response: DRF JSON response containing ``detail`` and ``code``.
    """
    if exc.tech_msg:
        LOGGER.error(
            "CoreException [%s]: %s",
            exc.error_code,
            exc.tech_msg,
            extra={"error_code": exc.error_code, **(exc.extra or {})},
        )
    return Response(
        {"detail": str(exc), "code": exc.error_code},
        status=exc.status_code,
    )
