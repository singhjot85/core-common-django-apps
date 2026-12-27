"""
Enumerations and choices for SMS delivery statuses and template categories.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _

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


class SMSTemplateInterfaceTypeChoices(models.TextChoices):
    """
    Template interface categories for SMS messages.
    """

    GENERAL = "general", _("General")
    OTP = "otp", _("OTP Verification")
    OTP_SEND = "otp_send", _("OTP Send")
    ACCOUNT_UNLOCK = "account_unlock", _("Account Unlock")


class EmailLogStatusChoices(models.TextChoices):
    """
    Delivery status choices for email dispatch logs.
    """

    QUEUED = "queued", _("Queued")
    IN_PROGRESS = "in_progress", _("In Progress")
    SUCCESS = "succeded", _("Succeded")
    FAILED = "failed", _("Failed")


class EmailTemplateInterfaceTypeChoices(models.TextChoices):
    """
    Template interface categories for email templates.
    """

    GENERAL = "general", _("General")
    OTP_SEND = "otp_send", _("OTP Send")
    OTP_VERIFICATION = "otp_verification", _("OTP Verification")
    ACCOUNT_UNLOCK = "account_unlock", _("Account Unlock")
    NOTIFICATION = "notification", _("Notification")
    INVOICE = "invoice", _("Invoice")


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
