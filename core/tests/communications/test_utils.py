"""Unit tests for core.apps.communications.utils send_email and send_sms helpers."""

import pytest

from core.apps.communications import get_email_log_model, get_sms_log_model
from core.apps.communications.constants import (
    EmailLogStatusChoices,
    EmailTemplateInterfaceTypeChoices,
    SMSLogStatusChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.apps.communications.factories import EmailTemplateFactory, SMSTemplateFactory
from core.apps.communications.utils import send_email, send_sms

EmailLog = get_email_log_model()
SMSLog = get_sms_log_model()


@pytest.mark.django_db
class TestCommunicationsUtils:
    """Verify send_email and send_sms render templates, dispatch, and queue logs."""

    def test_send_email_renders_dispatches_and_logs(
        self, settings, mailoutbox, run_on_commit
    ):
        """send_email renders template, delivers via locmem backend, and persists EmailLog."""
        comms = dict(getattr(settings, "CORE_COMMUNICATIONS_SETTINGS", {}))
        comms["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
        settings.CORE_COMMUNICATIONS_SETTINGS = comms

        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_SEND,
            subject="Hello {{ name }}",
            template="Code {{ code }}",
            html_template="<b>{{ code }}</b>",
        )

        with run_on_commit() as callbacks:
            output = send_email(
                "alice@example.com",
                EmailTemplateInterfaceTypeChoices.OTP_SEND,
                {"name": "Alice"},
                code="999000",
            )

        assert output.success is True
        assert len(mailoutbox) == 1
        assert mailoutbox[0].subject == "Hello Alice"
        assert mailoutbox[0].body == "Code 999000"
        assert len(callbacks) == 1

        log = EmailLog.objects.get(reference_id=output.tracking_id)
        assert log.recipient == "alice@example.com"
        assert log.status == EmailLogStatusChoices.SUCCESS.value

    def test_send_sms_renders_dispatches_and_logs(self, run_on_commit):
        """send_sms renders template, delivers via ConsoleSMSBackend, and persists SMSLog."""
        SMSTemplateFactory(
            interface_type=SMSTemplateInterfaceTypeChoices.OTP_SEND,
            template="Your OTP is {{ code }}",
        )

        with run_on_commit() as callbacks:
            output = send_sms(
                "+15551234567",
                SMSTemplateInterfaceTypeChoices.OTP_SEND,
                {"code": "112233"},
            )

        assert output.success is True
        assert len(callbacks) == 1

        log = SMSLog.objects.get(reference_id=output.tracking_id)
        assert log.recipient == "+15551234567"
        assert log.status == SMSLogStatusChoices.SUCCESS.value
