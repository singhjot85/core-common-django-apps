"""Unit tests for core.services.sms service, contracts, and backends."""

from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured

from core.apps.communications import get_sms_log_model
from core.apps.communications.constants import SMS_LOG_REGISTRY_KEY
from core.apps.integrations.constants import DefaultIntegrationKeyChoices
from core.apps.integrations.factories import IntegrationFactory
from core.apps.integrations.providers.sms.twilio import TwilioSMSBackend
from core.services import get_sms_service
from core.services.sms import MockSMSService, SMSInput, SMSOutput, SMSService
from core.services.sms.backends import BaseSMSBackend, ConsoleSMSBackend

SMSLog = get_sms_log_model()


class StubSMSBackend(BaseSMSBackend):
    """In-memory SMS backend capturing sent messages."""

    sent_messages: list[tuple[str, str, dict]] = []

    def send_sms(self, to: str, message: str, **kwargs) -> bool:
        self.__class__.sent_messages.append((to, message, kwargs))
        return True


class FailingSMSBackend(BaseSMSBackend):
    """Fake SMS backend raising an exception during send_sms."""

    def send_sms(self, to: str, message: str, **kwargs) -> bool:
        raise RuntimeError("SMS gateway timeout")


@pytest.mark.django_db
class TestSMSService:
    """Verify SMSService, MockSMSService, log queuing, and backends."""

    def test_send_with_backend_queues_log(self, run_on_commit):
        """SMSService dispatches via caller-selected backend and persists SMSLog."""
        StubSMSBackend.sent_messages = []
        service = get_sms_service()
        assert isinstance(service, SMSService)

        with run_on_commit() as callbacks:
            output = service.send(
                SMSInput(
                    to="+15550001234",
                    message="Your code is 1234",
                    tracking_id="sms-1",
                    extra={"priority": "high"},
                ),
                backend_class=f"{__name__}.StubSMSBackend",
                log_key=SMS_LOG_REGISTRY_KEY,
                default_from_number="+15559990000",
            )

        assert isinstance(output, SMSOutput)
        assert output.success is True
        assert output.status == "succeded"
        assert output.tracking_id == "sms-1"
        assert StubSMSBackend.sent_messages == [
            ("+15550001234", "Your code is 1234", {"priority": "high"})
        ]
        assert len(callbacks) == 1
        assert SMSLog.objects.filter(reference_id="sms-1").exists()

    def test_integration_mock_flag_routes_to_mock_service(self):
        """Passing a mock=True integration key resolves MockSMSService."""
        IntegrationFactory(
            integration_key=DefaultIntegrationKeyChoices.TEST,
            mock=True,
            is_active=True,
        )
        service = get_sms_service(integration=DefaultIntegrationKeyChoices.TEST)
        assert isinstance(service, MockSMSService)

    def test_send_exception_is_isolated_and_logged(self, run_on_commit):
        """Backend failure returns failed SMSOutput and records traceback."""
        service = SMSService()
        with run_on_commit():
            output = service.send(
                SMSInput(to="+15550003333", message="Fail"),
                backend_class=f"{__name__}.FailingSMSBackend",
                log_key=SMS_LOG_REGISTRY_KEY,
            )

        assert output.success is False
        assert output.status == "failed"
        assert "SMS gateway timeout" in output.message
        assert "RuntimeError" in output.traceback
        log = SMSLog.objects.get(reference_id=output.tracking_id)
        assert log.status == "failed"

    def test_send_unknown_log_key_raises(self):
        """An unregistered non-null log_key fails fast with ImproperlyConfigured."""
        service = SMSService()
        with pytest.raises(ImproperlyConfigured, match="Unknown service log key"):
            service.send(
                SMSInput(to="+15550003333", message="Fail"),
                backend_class=f"{__name__}.StubSMSBackend",
                log_key="does.not.exist",
            )

    def test_console_sms_backend_outputs_message(self, capsys):
        """ConsoleSMSBackend logs and prints formatted SMS content."""
        backend = ConsoleSMSBackend(_from="+10000000000")
        assert backend.send_sms("+15551112222", "Hello console") is True
        out = capsys.readouterr().out
        assert "[SMS to +15551112222]:" in out
        assert "Hello console" in out

    def test_twilio_backend_dispatches_via_sdk_and_handles_errors(self):
        """TwilioSMSBackend sends through SDK and isolates exceptions."""
        mock_client = MagicMock()
        with patch(
            "core.apps.integrations.providers.sms.twilio.Client",
            return_value=mock_client,
        ):
            backend = TwilioSMSBackend(
                account_sid="AC123",
                auth_token="tok",  # pragma: allowlist secret
                _from="+1999",
            )
            assert backend.send_sms("+1888", "OTP 42") is True
            mock_client.messages.create.assert_called_once_with(
                body="OTP 42", from_="+1999", to="+1888"
            )

            mock_client.messages.create.side_effect = RuntimeError("Twilio down")
            assert backend.send_sms("+1888", "OTP 42") is False

        with patch("core.apps.integrations.providers.sms.twilio.Client", None):
            backend = TwilioSMSBackend()
            with pytest.raises(ImproperlyConfigured, match="twilio package"):
                backend.send_sms("+1888", "OTP")

    def test_get_backend_init_kwargs_returns_credentials(self):
        """BaseSMSService forwards decrypted integration credentials to backends."""
        service = SMSService()
        creds = {
            "account_sid": "AC123",
            "auth_token": "tok",
        }  # pragma: allowlist secret
        with patch.object(service, "get_credentials", return_value=creds) as mock_get:
            assert service.get_backend_init_kwargs(StubSMSBackend) == creds
            mock_get.assert_called_once_with()
