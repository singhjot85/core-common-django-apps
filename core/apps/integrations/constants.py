"""
Enumerations and choices for integrations and credentials management.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class IntegrationKeyChoices(models.TextChoices):
    """
    Identify a third-party provider and the capability it supplies.
    """

    TWILIO_SMS = "twilio.sms", _("Twilio - SMS")
    TWILIO_EMAIL = "twilio.email", _("Twilio - Email")
    SENDGRID_EMAIL = "sendgrid.email", _("SendGrid - Email")
    AWS_SES_EMAIL = "aws_ses.email", _("AWS SES - Email")
    AWS_SNS_SMS = "aws_sns.sms", _("AWS SNS - SMS")
    RAZORPAY_PAYMENT = "razorpay.payment", _("Razorpay - Payment")


class CredentialsNameChoices(models.TextChoices):
    """
    Standard provider names for credentials management.
    """

    TWILIO = "twilio", _("Twilio")
    SENDGRID = "sendgrid", _("SendGrid")
    AWS_SES = "aws_ses", _("AWS SES")
    AWS_SNS = "aws_sns", _("AWS SNS")
    RAZORPAY = "razorpay", _("Razorpay")
    CUSTOM = "custom", _("Custom / Generic")
