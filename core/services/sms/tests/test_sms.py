"""
Unit tests for domain-agnostic core.services.sms service, contracts, adapters, and backends.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.core.exceptions import ImproperlyConfigured

from core.services import get_sms_service
from core.services.sms import (
    LoggingSMSServiceLogAdapter,
    MockSMSService,
    SMSInput,
    SMSOutput,
    SMSService,
    SMSServiceLogAdapter,
)
from core.services.sms.backends import (
    BaseSMSBackend,
    ConsoleSMSBackend,
    TwilioSMSBackend,
)


class RecordingSMSLogAdapter(SMSServiceLogAdapter):
    """Test adapter recording every SMS dispatch invocation in memory."""

    def __init__(self) -> None:
        self.events: list[tuple[SMSInput, SMSOutput, dict]] = []

    def _record(self, input_data: SMSInput, output_data: SMSOutput, **kwargs) -> str:
        self.events.append((input_data, output_data, kwargs))
        return output_data.tracking_id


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


class TestSMSService:
    """Verify SMSService, MockSMSService, log adapters, and SMS backends."""

    def test_send_with_backend_and_log_adapter(self):
        """SMSService(mock=False) dispatches via backend_class and records output."""
        # Arrange
        StubSMSBackend.sent_messages = []
        adapter = RecordingSMSLogAdapter()
        service = SMSService(mock=False)
        assert isinstance(service, SMSService)

        # Act
        output = service.send(
            SMSInput(
                to="+15550001234",
                message="Your code is 1234",
                tracking_id="sms-1",
                extra={"priority": "high"},
            ),
            backend_class=StubSMSBackend,
            log_adapter=adapter,
            template_id="tpl-sms-1",
        )

        # Assert
        assert isinstance(output, SMSOutput)
        assert output.success is True
        assert output.status == "succeded"
        assert output.tracking_id == "sms-1"
        assert output.backend == "StubSMSBackend"
        assert StubSMSBackend.sent_messages == [
            ("+15550001234", "Your code is 1234", {"priority": "high"})
        ]
        assert len(adapter.events) == 1
        assert adapter.events[0][2] == {"template_id": "tpl-sms-1"}

    def test_send_renders_template_via_callback(self):
        """Template renderer resolves body string from template_key and context."""
        # Arrange
        StubSMSBackend.sent_messages = []
        service = SMSService(mock=False)

        # Act
        output = service.send(
            SMSInput(to="+15550009999", template_key="otp", context={"code": "555666"}),
            backend_class=StubSMSBackend,
            template_renderer=lambda key, ctx: f"{key}:{ctx['code']}",
        )

        # Assert
        assert output.success is True
        assert StubSMSBackend.sent_messages == [("+15550009999", "otp:555666", {})]

    def test_default_without_integration_routes_to_mock_and_console_backend(
        self, capsys
    ):
        """Without an Integration record, get_sms_service() returns MockSMSService using console backend."""
        # Arrange
        StubSMSBackend.sent_messages = []
        adapter = RecordingSMSLogAdapter()
        service = get_sms_service(log_adapter=adapter)
        assert isinstance(service, MockSMSService)

        # Act
        output = service.send(
            SMSInput(to="+15550001111", message="Mock OTP"),
            backend_class=StubSMSBackend,
        )

        # Assert
        assert output.success is True
        assert output.backend == "ConsoleSMSBackend"
        assert StubSMSBackend.sent_messages == []
        assert len(adapter.events) == 1
        captured = capsys.readouterr()
        assert "[SMS to +15550001111]: Mock OTP" in captured.out

    def test_mock_sms_service_and_logging_adapter(self):
        """MockSMSService succeeds cleanly via console backend and logging adapter."""
        # Arrange
        service = MockSMSService()

        # Act
        output = service.send(SMSInput(to="+15550002222", message="Hi"))

        # Assert
        assert output.success is True
        assert output.status == "succeded"
        assert output.backend == "ConsoleSMSBackend"
        LoggingSMSServiceLogAdapter().record(SMSInput(to="+1"), output)

    def test_send_exception_is_isolated_and_recorded(self):
        """Backend failure is captured into SMSOutput and sent to log adapter."""
        # Arrange
        adapter = RecordingSMSLogAdapter()
        service = SMSService(mock=False, log_adapter=adapter)

        # Act
        output = service.send(
            SMSInput(to="+15550003333", message="Fail"),
            backend_class=FailingSMSBackend,
        )

        # Assert
        assert output.success is False
        assert output.status == "failed"
        assert "SMS gateway timeout" in output.message
        assert "RuntimeError" in output.traceback
        assert len(adapter.events) == 1

    def test_integration_credentials_injected_into_twilio_backend(self):
        """Integration credentials populate TwilioSMSBackend parameters automatically."""
        fake_integration = SimpleNamespace(
            mock=False,
            credentials=SimpleNamespace(
                details={
                    "account_sid": "AC_live",
                    "auth_token": "tok_live",  # pragma: allowlist secret
                    "_from": "+1999555",
                },
            ),
        )
        service = get_sms_service(integration=fake_integration)
        assert isinstance(service, SMSService)

        mock_client = MagicMock()
        with patch(
            "core.services.sms.backends.twilio.Client", return_value=mock_client
        ) as client_cls:
            output = service.send(
                SMSInput(to="+1888000", message="OTP 777"),
                backend_class=TwilioSMSBackend,
            )

        assert output.success is True
        client_cls.assert_called_once_with("AC_live", "tok_live")
        mock_client.messages.create.assert_called_once_with(
            body="OTP 777", from_="+1999555", to="+1888000"
        )

    def test_console_sms_backend_outputs_message(self, capsys):
        """ConsoleSMSBackend logs and prints formatted SMS content."""
        # Arrange
        backend = ConsoleSMSBackend(_from="+10000000000")

        # Act
        ok = backend.send_sms("+15551112222", "Hello console")

        # Assert
        assert ok is True
        captured = capsys.readouterr()
        assert "[SMS to +15551112222]: Hello console" in captured.out

    def test_twilio_backend_dispatches_via_sdk_and_handles_errors(self):
        """TwilioSMSBackend creates message with SDK and isolates SDK exceptions."""
        # Arrange
        mock_client = MagicMock()
        with patch(
            "core.services.sms.backends.twilio.Client", return_value=mock_client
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

        with patch("core.services.sms.backends.twilio.Client", None):
            backend = TwilioSMSBackend()
            with pytest.raises(ImproperlyConfigured, match="twilio package"):
                backend.send_sms("+1888", "OTP")
