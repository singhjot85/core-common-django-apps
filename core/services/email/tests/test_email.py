"""Unit tests for core.services.email service, contracts, and backends."""

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives

from core.apps.communications import get_email_log_model
from core.apps.communications.constants import (
    EMAIL_LOG_REGISTRY_KEY,
    CommunicationIntegrationKeyChoices,
)
from core.apps.integrations.constants import DefaultIntegrationKeyChoices
from core.apps.integrations.factories import (
    CredentialsManagerFactory,
    IntegrationFactory,
)
from core.services import get_email_service
from core.services.email import EmailInput, EmailOutput, EmailService, MockEmailService
from core.services.email.backends import CoreConsoleEmailBackend

EmailLog = get_email_log_model()


class RecordingEmailBackend:
    """Fake email backend capturing constructor kwargs and open() calls."""

    last_instance = None

    def __init__(self, fail_silently: bool = False, **kwargs) -> None:
        self.fail_silently = fail_silently
        self.kwargs = kwargs
        self.opened = False
        RecordingEmailBackend.last_instance = self

    def open(self) -> bool:
        self.opened = True
        return True

    def send_messages(self, email_messages):
        return len(email_messages)


class FailingEmailBackend:
    """Fake email backend raising an exception during send_messages."""

    def __init__(self, fail_silently: bool = False, **kwargs) -> None:
        self.fail_silently = fail_silently

    def open(self) -> bool:
        return True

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

    def test_build_backend_passes_fresh_integration_credentials_and_opens(self):
        """EmailService._build_backend() forwards decrypted creds and calls open()."""
        creds = CredentialsManagerFactory(
            details={
                "api_key": "live-key",  # pragma: allowlist secret
                "fail_silently": True,
            }
        )
        IntegrationFactory(
            integration_key=CommunicationIntegrationKeyChoices.SMTP_MAIL,
            credentials=creds,
            mock=False,
            is_active=True,
        )
        service = get_email_service(
            integration=CommunicationIntegrationKeyChoices.SMTP_MAIL
        )
        backend = service._build_backend(
            RecordingEmailBackend,
            fail_silently=False,
        )
        assert backend.opened is True
        assert backend.kwargs == {"api_key": "live-key"}  # pragma: allowlist secret
        # Explicit caller kwargs take precedence over credential defaults.
        assert backend.fail_silently is False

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
