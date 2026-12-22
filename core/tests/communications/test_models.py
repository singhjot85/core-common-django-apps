"""Unit tests for core.apps.communications models, registry, and template rendering."""

import pytest

from core.apps.communications import (
    get_email_log_model,
    get_email_template_model,
    get_sms_log_model,
    get_sms_template_model,
)
from core.apps.communications.constants import (
    EMAIL_LOG_REGISTRY_KEY,
    SMS_LOG_REGISTRY_KEY,
    EmailLogStatusChoices,
    EmailTemplateInterfaceTypeChoices,
    SMSLogStatusChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.apps.communications.factories import EmailTemplateFactory, SMSTemplateFactory
from core.services.registry import service_log_registry

EmailLog = get_email_log_model()
EmailTemplate = get_email_template_model()
SMSLog = get_sms_log_model()
SMSTemplate = get_sms_template_model()


@pytest.mark.django_db
class TestCommunicationsModels:
    """Verify template rendering, log registration, and record_service_log behavior."""

    def test_log_models_are_registered(self):
        """CommunicationsConfig.ready() registers both email and SMS log models."""
        assert service_log_registry.get(EMAIL_LOG_REGISTRY_KEY) is EmailLog
        assert service_log_registry.get(SMS_LOG_REGISTRY_KEY) is SMSLog

    def test_email_template_render_with_and_without_html(self):
        """render_email_template returns (subject, html, plain) with html=None when empty."""
        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_SEND,
            subject="Code for {{ name }}",
            template="Plain {{ code }}",
            html_template="<p>HTML {{ code }}</p>",
        )
        subject, html, plain = EmailTemplate.render_email_template(
            EmailTemplateInterfaceTypeChoices.OTP_SEND,
            {"name": "Alice", "code": "123456"},
        )
        assert subject == "Code for Alice"
        assert html == "<p>HTML 123456</p>"
        assert plain == "Plain 123456"

        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.NOTIFICATION,
            subject="Plain Only",
            template="Hello {{ name }}",
            html_template="",
        )
        subject, html, plain = EmailTemplate.render_email_template(
            EmailTemplateInterfaceTypeChoices.NOTIFICATION,
            {"name": "Bob"},
        )
        assert subject == "Plain Only"
        assert html is None
        assert plain == "Hello Bob"

    def test_email_log_record_service_log(self):
        """AbstractEmailLog.record_service_log persists rendered content and template FK."""
        template = EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_VERIFICATION,
            subject="Verified",
            template="Done",
        )
        log = EmailLog.record_service_log(
            {
                "tracking_id": "trk-email-1",
                "to": "audit@example.com",
                "subject": "Verified",
                "template_key": EmailTemplateInterfaceTypeChoices.OTP_VERIFICATION,
                "plain_body": "Done",
                "html_body": "<p>Done</p>",
            },
            {
                "tracking_id": "trk-email-1",
                "status": EmailLogStatusChoices.SUCCESS.value,
                "message": "Delivered",
                "traceback": "",
            },
        )
        assert log.reference_id == "trk-email-1"
        assert log.recipient == "audit@example.com"
        assert log.status == EmailLogStatusChoices.SUCCESS.value
        assert log.template == template
        assert log.plain_content == "Done"
        assert log.html_content == "<p>Done</p>"

    def test_sms_template_render_and_log_record_service_log(self):
        """SMSTemplate renders text and SMSLog.record_service_log persists the row."""
        template = SMSTemplateFactory(
            interface_type=SMSTemplateInterfaceTypeChoices.OTP,
            template="Your code is {{ code }}",
        )
        rendered = SMSTemplate.render_sms_template(
            SMSTemplateInterfaceTypeChoices.OTP, {"code": "654321"}
        )
        assert rendered == "Your code is 654321"

        log = SMSLog.record_service_log(
            {
                "tracking_id": None,
                "to": "+15559876543",
                "template_key": SMSTemplateInterfaceTypeChoices.OTP,
            },
            {
                "tracking_id": "trk-sms-1",
                "status": SMSLogStatusChoices.SUCCESS.value,
                "message": "Delivered",
            },
        )
        assert log.reference_id == "trk-sms-1"
        assert log.recipient == "+15559876543"
        assert log.status == SMSLogStatusChoices.SUCCESS.value
        assert log.template == template
