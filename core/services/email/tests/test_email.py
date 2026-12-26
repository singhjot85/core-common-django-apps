"""Unit tests for core.services.email service, contracts, and backends."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives

from core.apps.communications import get_email_log_model
from core.apps.communications.constants import EMAIL_LOG_REGISTRY_KEY
from core.apps.integrations.constants import DefaultIntegrationKeyChoices
from core.apps.integrations.factories import IntegrationFactory
from core.apps.integrations.providers.email.sendgrid import SendGridEmailBackend
from core.services import get_email_service
from core.services.email import EmailInput, EmailOutput, EmailService, MockEmailService
from core.services.email.backends import CoreConsoleEmailBackend

EmailLog = get_email_log_model()


class FailingEmailBackend:
    """Fake email backend raising an exception during send_messages."""

    def __init__(self, fail_silently: bool = False, **kwargs) -> None:
        self.fail_silently = fail_silently

    def send_messages(self, email_messages):
        raise RuntimeError("SMTP server unavailable")


@pytest.mark.django_db
class TestEmailService:
    """Verify EmailService, MockEmailService, log queuing, and backends."""

    def test_send_with_locmem_backend_queues_log(self, mailoutbox, run_on_commit):
        """EmailService sends via backend_class and persists EmailLog on commit."""
        service = get_email_service()
        assert isinstance(service, EmailService)

        with run_on_commit() as callbacks:
            output = service.send(
                EmailInput(
                    to="user@example.com",
                    subject="Welcome",
                    plain_body="Plain body",
                    html_body="<p>HTML body</p>",
                    tracking_id="trk-123",
                ),
                backend_class="django.core.mail.backends.locmem.EmailBackend",
                log_key=EMAIL_LOG_REGISTRY_KEY,
                default_from_email="noreply@acme.com",
            )

        assert isinstance(output, EmailOutput)
        assert output.success is True
        assert output.status == "succeded"
        assert output.tracking_id == "trk-123"
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ["user@example.com"]
        assert mailoutbox[0].from_email == "noreply@acme.com"
        assert mailoutbox[0].alternatives == [("<p>HTML body</p>", "text/html")]
        assert len(callbacks) == 1
        assert EmailLog.objects.filter(reference_id="trk-123").exists()

    def test_integration_mock_flag_routes_to_mock_service(self):
        """Passing a mock=True integration key resolves MockEmailService."""
        IntegrationFactory(
            integration_key=DefaultIntegrationKeyChoices.TEST,
            mock=True,
            is_active=True,
        )
        service = get_email_service(integration=DefaultIntegrationKeyChoices.TEST)
        assert isinstance(service, MockEmailService)

    def test_send_exception_is_isolated_and_logged(self, run_on_commit):
        """Backend failure returns failed EmailOutput and logs error trace."""
        service = EmailService()
        with run_on_commit():
            output = service.send(
                EmailInput(to="fail@example.com", subject="Fail", plain_body="Oops"),
                backend_class=f"{__name__}.FailingEmailBackend",
                log_key=EMAIL_LOG_REGISTRY_KEY,
            )

        assert output.success is False
        assert output.status == "failed"
        assert "SMTP server unavailable" in output.message
        assert "RuntimeError" in output.traceback
        log = EmailLog.objects.get(reference_id=output.tracking_id)
        assert log.status == "failed"

    def test_send_unknown_log_key_raises(self):
        """An unregistered non-null log_key fails fast with ImproperlyConfigured."""
        service = EmailService()
        with pytest.raises(ImproperlyConfigured, match="Unknown service log key"):
            service.send(
                EmailInput(to="a@b.com", subject="Hi", plain_body="Body"),
                backend_class="django.core.mail.backends.locmem.EmailBackend",
                log_key="does.not.exist",
            )

    def test_console_email_backend_dispatches(self, capsys):
        """CoreConsoleEmailBackend emits message to stdout and returns count."""
        backend = CoreConsoleEmailBackend()
        msg = EmailMultiAlternatives(
            subject="Console Test",
            body="Body line",
            from_email="noreply@example.com",
            to=["user@example.com"],
        )
        assert backend.send_messages([msg]) == 1
        assert "Console Test" in capsys.readouterr().out

    def test_sendgrid_backend_requires_api_key_and_dispatches(self):
        """SendGridEmailBackend validates api_key and sends via SendGridAPIClient."""
        with pytest.raises(ImproperlyConfigured, match="API Key not configured"):
            SendGridEmailBackend()

        mock_client = MagicMock()
        mock_client.send.return_value = SimpleNamespace(status_code=202)
        fake_mail_cls = MagicMock(
            side_effect=lambda **kwargs: SimpleNamespace(**kwargs)
        )
        fake_mail_mod = SimpleNamespace(Mail=fake_mail_cls)
        fake_sendgrid_mod = SimpleNamespace(helpers=SimpleNamespace(mail=fake_mail_mod))

        msg = EmailMultiAlternatives(
            subject="SG Test",
            body="Plain",
            from_email="sender@example.com",
            to=["user@example.com"],
            headers={"message-id": "msg-1"},
        )
        msg.attach_alternative("<p>Plain</p>", "text/html")

        with (
            patch.dict(
                sys.modules,
                {
                    "sendgrid": fake_sendgrid_mod,
                    "sendgrid.helpers": fake_sendgrid_mod.helpers,
                    "sendgrid.helpers.mail": fake_mail_mod,
                },
            ),
            patch(
                "core.apps.integrations.providers.email.sendgrid.SendGridAPIClient",
                return_value=mock_client,
            ),
        ):
            backend = SendGridEmailBackend(
                api_key="SG.test-key"  # pragma: allowlist secret
            )
            assert backend.send_messages([msg]) == 1
            fake_mail_cls.assert_called_once()
            mock_client.send.assert_called_once()
