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
    AUTH = "auth", _("Authentication")
    NOTIFICATION = "notification", _("Notification")
    INVOICE = "invoice", _("Invoice")
