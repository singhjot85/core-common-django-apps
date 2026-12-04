"""
Unit tests for domain-agnostic core.services.email service, contracts, adapters, and backends.
"""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives
from django.core.mail.backends.locmem import EmailBackend as LocMemEmailBackend

from core.services import get_email_service
from core.services.email import (
    EmailInput,
    EmailOutput,
    EmailService,
    EmailServiceLogAdapter,
    LoggingEmailServiceLogAdapter,
    MockEmailService,
)
from core.services.email.backends import CoreConsoleEmailBackend, SendGridEmailBackend


class RecordingEmailLogAdapter(EmailServiceLogAdapter):
    """Test adapter recording every email dispatch invocation in memory."""

    def __init__(self) -> None:
        self.events: list[tuple[EmailInput, EmailOutput, dict]] = []

    def _record(
        self,
        input_data: EmailInput,
        output_data: EmailOutput,
        **kwargs,
    ) -> str:
        self.events.append((input_data, output_data, kwargs))
        return output_data.tracking_id


class FailingEmailBackend:
    """Fake email backend raising an exception during send_messages."""

    def send_messages(self, email_messages):
        raise RuntimeError("SMTP server unavailable")


class TestEmailService:
    """Verify EmailService, MockEmailService, log adapters, and email backends."""

    def test_send_with_locmem_backend_and_log_adapter(self, mailoutbox):
        """Live EmailService(mock=False) sends via backend_class and invokes log adapter."""
        # Arrange
        adapter = RecordingEmailLogAdapter()
        service = EmailService(mock=False)
        assert isinstance(service, EmailService)

        # Act
        output = service.send(
            EmailInput(
                to="user@example.com",
                subject="Welcome",
                plain_body="Plain body",
                html_body="<p>HTML body</p>",
                from_email="noreply@acme.com",
                tracking_id="trk-123",
            ),
            backend_class=LocMemEmailBackend,
            log_adapter=adapter,
            template_id="tpl-1",
        )

        # Assert
        assert isinstance(output, EmailOutput)
        assert output.success is True
        assert output.status == "succeded"
        assert output.tracking_id == "trk-123"
        assert output.backend == "EmailBackend"
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ["user@example.com"]
        assert mailoutbox[0].subject == "Welcome"
        assert len(adapter.events) == 1
        recorded_input, recorded_output, recorded_kwargs = adapter.events[0]
        assert recorded_input.from_email == "noreply@acme.com"
        assert recorded_output == output
        assert recorded_kwargs == {"template_id": "tpl-1"}

    def test_send_renders_template_via_callback(self, mailoutbox):
        """Template renderer callback populates subject, plain body, and HTML body."""
        # Arrange
        service = EmailService(mock=False)

        def renderer(key, ctx):
            return (
                f"Hello {ctx['name']} ({key})",
                f"Code: {ctx['code']}",
                f"<b>{ctx['code']}</b>",
            )

        # Act
        output = service.send(
            EmailInput(
                to="alice@example.com",
                template_key="auth",
                context={"name": "Alice", "code": "999111"},
            ),
            backend_class=LocMemEmailBackend,
            default_from_email="default@acme.com",
            template_renderer=renderer,
        )

        # Assert
        assert output.success is True
        assert len(mailoutbox) == 1
        assert mailoutbox[0].subject == "Hello Alice (auth)"
        assert mailoutbox[0].body == "Code: 999111"
        assert mailoutbox[0].from_email == "default@acme.com"
        assert mailoutbox[0].alternatives == [("<b>999111</b>", "text/html")]

    def test_default_without_integration_routes_to_mock_and_console_backend(
        self, mailoutbox, capsys
    ):
        """Without an Integration record, get_email_service() returns MockEmailService using console backend."""
        # Arrange
        adapter = RecordingEmailLogAdapter()
        service = get_email_service(log_adapter=adapter)
        assert isinstance(service, MockEmailService)

        # Act
        output = service.send(
            EmailInput(
                to="mock@example.com",
                subject="Mock Console Subject",
                plain_body="Mock Console Body",
            ),
            backend_class=LocMemEmailBackend,
        )

        # Assert
        assert output.success is True
        assert output.backend == "CoreConsoleEmailBackend"
        assert len(mailoutbox) == 0
        assert len(adapter.events) == 1
        captured = capsys.readouterr()
        assert "Mock Console Subject" in captured.out

    def test_mock_email_service_and_logging_adapter(self, caplog):
        """MockEmailService always succeeds using console backend and logging adapter."""
        # Arrange
        service = MockEmailService()

        # Act
        output = service.send(
            EmailInput(to="dev@example.com", subject="Sim", plain_body="Hello")
        )

        # Assert
        assert output.success is True
        assert output.status == "succeded"
        assert output.backend == "CoreConsoleEmailBackend"
        LoggingEmailServiceLogAdapter().record(EmailInput(to="a@b.com"), output)

    def test_send_exception_is_isolated_and_recorded(self):
        """Backend failure returns failed EmailOutput and records traceback in adapter."""
        # Arrange
        adapter = RecordingEmailLogAdapter()
        service = EmailService(mock=False, log_adapter=adapter)

        # Act
        output = service.send(
            EmailInput(to="fail@example.com", subject="Fail", plain_body="Oops"),
            backend_class=FailingEmailBackend,
        )

        # Assert
        assert output.success is False
        assert output.status == "failed"
        assert "SMTP server unavailable" in output.message
        assert "RuntimeError" in output.traceback
        assert len(adapter.events) == 1

    def test_send_injects_integration_credentials_into_sendgrid(self):
        """Integration credentials populate SendGrid api_key automatically during build_backend."""
        # Arrange
        fake_integration = SimpleNamespace(
            mock=False,
            credentials=SimpleNamespace(
                details={
                    "api_key": "SG.from-integration",  # pragma: allowlist secret
                    "from_email": "creds@example.com",
                },
            ),
        )
        mock_client = MagicMock()
        mock_client.send.return_value = SimpleNamespace(status_code=202)
        fake_mail_mod = SimpleNamespace(
            Mail=MagicMock(side_effect=lambda **kwargs: SimpleNamespace(**kwargs))
        )
        fake_sendgrid_mod = SimpleNamespace(helpers=SimpleNamespace(mail=fake_mail_mod))

        service = get_email_service(integration=fake_integration)
        assert isinstance(service, EmailService)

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
                "core.services.email.backends.sendgrid.SendGridAPIClient",
                return_value=mock_client,
            ) as sg_cls,
        ):
            output = service.send(
                EmailInput(to="user@example.com", subject="Creds", plain_body="Hi"),
                backend_class=SendGridEmailBackend,
            )

        assert output.success is True
        sg_cls.assert_called_once_with("SG.from-integration")
        assert fake_mail_mod.Mail.call_args.kwargs["from_email"] == "creds@example.com"

    def test_console_email_backend_dispatches(self, capsys):
        """CoreConsoleEmailBackend emits message to stdout and returns count."""
        # Arrange
        backend = CoreConsoleEmailBackend()
        msg = EmailMultiAlternatives(
            subject="Console Test",
            body="Body line",
            from_email="noreply@example.com",
            to=["user@example.com"],
        )

        # Act
        sent = backend.send_messages([msg])

        # Assert
        assert sent == 1
        captured = capsys.readouterr()
        assert "Console Test" in captured.out

    def test_sendgrid_backend_requires_api_key(self):
        """SendGridEmailBackend raises ImproperlyConfigured when api_key is missing."""
        with pytest.raises(ImproperlyConfigured, match="API Key not configured"):
            SendGridEmailBackend()

    def test_sendgrid_backend_dispatches_via_client(self):
        """SendGridEmailBackend sends converted Mail objects through SendGridAPIClient."""
        # Arrange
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
                "core.services.email.backends.sendgrid.SendGridAPIClient",
                return_value=mock_client,
            ),
        ):
            secret_key = "SG.test-key"  # pragma: allowlist secret
            backend = SendGridEmailBackend(api_key=secret_key)
            # Act
            sent = backend.send_messages([msg])

        # Assert
        assert sent == 1
        fake_mail_cls.assert_called_once()
        mock_client.send.assert_called_once()
