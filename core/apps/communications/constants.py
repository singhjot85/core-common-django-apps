"""
Enumerations and choices for SMS delivery statuses and template categories.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _

from core.libraries.swappable_settings import LazyDynamicChoices

EMAIL_LOG_REGISTRY_KEY = "communications.emaillog"
SMS_LOG_REGISTRY_KEY = "communications.smslog"


class SMSLogStatusChoices(models.TextChoices):
    """
    Delivery status choices for SMS dispatch logs.
    """

    QUEUED = "queued", _("Queued")
    IN_PROGRESS = "in_progress", _("In Progress")
    SUCCESS = "succeded", _("Succeded")
    FAILED = "failed", _("Failed")


class EmailLogStatusChoices(models.TextChoices):
    """
    Delivery status choices for email dispatch logs.
    """

    QUEUED = "queued", _("Queued")
    IN_PROGRESS = "in_progress", _("In Progress")
    SUCCESS = "succeded", _("Succeded")
    FAILED = "failed", _("Failed")


class DefaultSMSTemplateInterfaceTypeChoices(models.TextChoices):
    """
    Default template interface categories owned by ``core.apps.communications``.
    """

    GENERAL = "general", _("General")


class DefaultEmailTemplateInterfaceTypeChoices(models.TextChoices):
    """
    Default template interface categories owned by ``core.apps.communications``.
    """

    BASE_TEMPLATE = "base_template", _("Base Template")
    GENERAL = "general", _("General")
    NOTIFICATION = "notification", _("Notification")


SMSTemplateInterfaceTypeChoices = LazyDynamicChoices()
EmailTemplateInterfaceTypeChoices = LazyDynamicChoices()

# Seed defaults eagerly so class-level declarations see them immediately, while
# consuming apps contribute their own template types in AppConfig.ready().
SMSTemplateInterfaceTypeChoices.contribute(DefaultSMSTemplateInterfaceTypeChoices)
EmailTemplateInterfaceTypeChoices.contribute(DefaultEmailTemplateInterfaceTypeChoices)


def get_sms_template_interface_type_choices() -> list[tuple]:
    """
    Return runtime SMS template interface choices from ``SMSTemplateInterfaceTypeChoices``.
    """
    return SMSTemplateInterfaceTypeChoices.choices


def get_email_template_interface_type_choices() -> list[tuple]:
    """
    Return runtime email template interface choices from ``EmailTemplateInterfaceTypeChoices``.
    """
    return EmailTemplateInterfaceTypeChoices.choices


class CommunicationIntegrationKeyChoices(models.TextChoices):
    """
    Communication integration capability keys contributed by ``core.apps.communications``.

    Registered into ``core.apps.integrations.constants.IntegrationKeyChoices``
    during ``CommunicationsConfig.ready()``.
    """

    SMTP_MAIL = "smtp_mail", _("SMTP e-Mail")
    TWILIO_SMS = "twilio_sms", _("Twilio SMS")


class CommunicationCredentialsNameChoices(models.TextChoices):
    """
    Communication credential provider names contributed by ``core.apps.communications``.

    Registered into ``core.apps.integrations.constants.CredentialsNameChoices``
    during ``CommunicationsConfig.ready()``.
    """

    SMTP_MAIL = "smtp_mail", _("SMTP e-Mail")
    TWILIO_SMS = "twilio_sms", _("Twilio SMS")
