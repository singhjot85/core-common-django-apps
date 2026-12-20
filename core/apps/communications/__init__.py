import typing

from django.apps import apps as django_apps
from django.conf import settings

from core.apps.communications.app_settings import CommunicationsSettings

if typing.TYPE_CHECKING:
    from .models_abstract import (
        AbstractEmailLog,
        AbstractEmailTemplate,
        AbstractSMSLog,
        AbstractSMSTemplate,
    )


app_settings: CommunicationsSettings = CommunicationsSettings()


def get_email_log_model():
    """Return the configured EmailLog model."""
    return typing.cast(
        type["AbstractEmailLog"],
        django_apps.get_model(
            settings.COMMUNICATIONS_EMAIL_LOG_MODEL, require_ready=False
        ),
    )


def get_email_template_model():
    """Return the configured EmailTemplate model."""
    return typing.cast(
        type["AbstractEmailTemplate"],
        django_apps.get_model(
            settings.COMMUNICATIONS_EMAIL_TEMPLATE_MODEL, require_ready=False
        ),
    )


def get_sms_log_model():
    """Return the configured SMSLog model."""
    return typing.cast(
        type["AbstractSMSLog"],
        django_apps.get_model(
            settings.COMMUNICATIONS_SMS_LOG_MODEL, require_ready=False
        ),
    )


def get_sms_template_model():
    """Return the configured SMSTemplate model."""
    return typing.cast(
        type["AbstractSMSTemplate"],
        django_apps.get_model(
            settings.COMMUNICATIONS_SMS_TEMPLATE_MODEL, require_ready=False
        ),
    )
