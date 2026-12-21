from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from core.apps.communications.constants import (
    EmailLogStatusChoices,
    EmailTemplateInterfaceTypeChoices,
    SMSLogStatusChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.services.logging import ServiceLogModelMixin
from core.utils.models import BaseLogModel, BaseTemplateModel


class AbstractEmailTemplate(BaseTemplateModel):
    """
    Versioned database template for email communications.

    Stores localized subject line and HTML/plain text template bodies.
    Inherits schema-level caching and versioning via ``BaseTemplateModel``.

    Attributes:
        subject (str): Email subject template string supporting template variables.
        html_template (str): HTML formatted email template body.
    """

    INTERFACE_TYPE_CHOICES = EmailTemplateInterfaceTypeChoices.choices
    TEMPLATE_FIELDS = BaseTemplateModel.TEMPLATE_FIELDS | {
        "subject": "txt",
        "html_template": "html",
    }
    CACHABLE_FIELDS = tuple(TEMPLATE_FIELDS)

    subject = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name=_("Subject Template"),
        help_text=_("Email subject line template supporting placeholders."),
    )
    html_template = models.TextField(
        verbose_name=_("HTML Template content"),
        null=True,
        blank=True,
        help_text=_("HTML email template body."),
    )

    class Meta(BaseTemplateModel.Meta):
        abstract = True
        verbose_name = _("Email Template")
        verbose_name_plural = _("Email Templates")

    def __str__(self) -> str:
        """
        Return human-readable interface type, version, and subject.

        Returns:
            str: Formatted string representing template identity.
        """
        return f"{self.interface_type} v{self.version} ({self.subject or 'No subject'})"

    @classmethod
    def render_email_template(
        cls, template_name: str, rendering_context: dict
    ) -> tuple[str, str | None, str]:
        """Render an email template's subject, optional HTML, and plain text fields."""
        subject = cls.render_field(template_name, rendering_context, field="subject")
        html_source = cls.get_template_source(template_name, "html_template")
        html = (
            cls.render_field(template_name, rendering_context, field="html_template")
            if html_source
            else None
        )
        plain_text = cls.render_field(template_name, rendering_context)
        return subject, html, plain_text


class AbstractEmailLog(BaseLogModel, ServiceLogModelMixin):
    """
    Log of email dispatches tracking delivery status, recipient, and backend used.

    Inherits standard audit timestamps, status tracking, and error messaging from ``BaseLogModel``.

    Relations:
        template (ForeignKey): Optional reference to the EmailTemplate used for rendering.

    Attributes:
        recipient (str): Destination email address.
        subject (str): Final rendered email subject line.
        context (dict): Serialized context dictionary supplied during rendering.
        backend (str): Identifier name of the delivery backend used.
    """

    REGISTRY_KEY = "communications.emaillog"
    STATUS = EmailLogStatusChoices.choices

    recipient = models.CharField(
        max_length=255,
        verbose_name=_("Recipient Email"),
        db_index=True,
    )
    subject = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        verbose_name=_("Subject"),
    )
    template = models.ForeignKey(
        settings.COMMUNICATIONS_EMAIL_TEMPLATE_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="email_logs",
        verbose_name=_("Template"),
    )
    context = models.JSONField(
        default=dict,
        blank=True,
        verbose_name=_("Context Data"),
    )
    backend = models.CharField(
        max_length=128,
        blank=True,
        default="",
        verbose_name=_("Backend"),
    )

    class Meta(BaseLogModel.Meta):
        abstract = True
        verbose_name = _("Email Log")
        verbose_name_plural = _("Email Logs")

    def __str__(self) -> str:
        """
        Return recipient and delivery status summary.

        Returns:
            str: Formatted string of recipient, status display, and primary key.
        """
        return f"Email to {self.recipient} [{self.get_status_display()}] ({self.pk})"


class AbstractSMSTemplate(BaseTemplateModel):
    """
    Versioned database template for SMS messages.

    Stores localized SMS text templates with variable substitution placeholders.
    Inherits schema-level caching and versioning via ``BaseTemplateModel``.
    """

    INTERFACE_TYPE_CHOICES = SMSTemplateInterfaceTypeChoices.choices

    @classmethod
    def render_sms_template(cls, template_name: str, rendering_context: dict) -> str:
        """Render an SMS template's text field in the current tenant schema."""
        return cls.render_field(template_name, rendering_context)

    class Meta(BaseTemplateModel.Meta):
        abstract = True
        verbose_name = _("SMS Template")
        verbose_name_plural = _("SMS Templates")

    def __str__(self) -> str:
        """
        Return the human-readable template interface type and version.

        Returns:
            str: Formatted string representing template identity.
        """
        return f"{self.interface_type} v{self.version}"


class AbstractSMSLog(BaseLogModel, ServiceLogModelMixin):
    """
    Log of SMS dispatches tracking delivery status, recipient phone, and backend used.

    Inherits standard audit timestamps, status tracking, and error messaging from ``BaseLogModel``.

    Relations:
        template (ForeignKey): Optional reference to the SMSTemplate used for rendering.

    Attributes:
        recipient (str): Destination phone number.
        context (dict): Serialized context dictionary supplied during rendering.
        backend (str): Identifier name of the delivery backend used.
    """

    REGISTRY_KEY = "communications.smslog"
    STATUS = SMSLogStatusChoices.choices

    recipient = models.CharField(
        max_length=64,
        verbose_name=_("Recipient Phone"),
        db_index=True,
    )
    template = models.ForeignKey(
        settings.COMMUNICATIONS_SMS_TEMPLATE_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sms_logs",
        verbose_name=_("Template"),
    )
    context = models.JSONField(
        default=dict,
        blank=True,
        verbose_name=_("Context Data"),
    )
    backend = models.CharField(
        max_length=128,
        blank=True,
        default="",
        verbose_name=_("Backend"),
    )

    class Meta(BaseLogModel.Meta):
        abstract = True
        verbose_name = _("SMS Log")
        verbose_name_plural = _("SMS Logs")

    def __str__(self) -> str:
        """
        Return recipient and delivery status summary.

        Returns:
            str: Formatted string of recipient, status display, and primary key.
        """
        return f"SMS to {self.recipient} [{self.get_status_display()}] ({self.pk})"
