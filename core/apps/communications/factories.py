import factory

from core.apps.communications import (
    get_email_log_model,
    get_email_template_model,
    get_sms_log_model,
    get_sms_template_model,
)
from core.apps.communications.constants import (
    EmailLogStatusChoices,
    EmailTemplateInterfaceTypeChoices,
    SMSLogStatusChoices,
    SMSTemplateInterfaceTypeChoices,
)

EmailLog = get_email_log_model()
EmailTemplate = get_email_template_model()
SMSLog = get_sms_log_model()
SMSTemplate = get_sms_template_model()


class EmailTemplateFactory(factory.django.DjangoModelFactory):
    """Factory for generating versioned EmailTemplate records."""

    class Meta:
        model = EmailTemplate

    interface_type = EmailTemplateInterfaceTypeChoices.AUTH
    subject = "Welcome {{ name }}"
    template = "Hello {{ name }}."
    html_template = "<p>Hello {{ name }}.</p>"
    version = "1.0.0"


class EmailLogFactory(factory.django.DjangoModelFactory):
    """Factory for generating EmailLog audit records."""

    class Meta:
        model = EmailLog

    recipient = factory.Faker("email")
    subject = "Test Notification"
    status = EmailLogStatusChoices.SUCCESS
    backend = "ConsoleEmailBackend"
    message = "Delivered"


class SMSTemplateFactory(factory.django.DjangoModelFactory):
    """Factory for generating versioned SMSTemplate records."""

    class Meta:
        model = SMSTemplate

    interface_type = SMSTemplateInterfaceTypeChoices.OTP
    template = "Your code is {{ code }}"
    version = "1.0.0"


class SMSLogFactory(factory.django.DjangoModelFactory):
    """Factory for generating SMSLog audit records."""

    class Meta:
        model = SMSLog

    recipient = "+15551234567"
    status = SMSLogStatusChoices.SUCCESS
    backend = "ConsoleSMSBackend"
    message = "Delivered"
