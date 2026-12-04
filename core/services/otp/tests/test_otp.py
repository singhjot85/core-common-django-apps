"""
Unit tests for the unified core.services.otp service, contracts, and adapters.
"""

from django.core.cache import cache
from django.core.mail.backends.locmem import EmailBackend as LocMemEmailBackend

from core.services.otp import (
    LoggingOTPServiceLogAdapter,
    OTPSendInput,
    OTPService,
    OTPServiceLogAdapter,
    OTPVerifyInput,
)
from core.services.sms.backends import BaseSMSBackend


class RecordingOTPLogAdapter(OTPServiceLogAdapter):
    """In-memory adapter capturing OTP lifecycle events."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object, object, dict]] = []

    def _record(self, event: str, input_data, output_data, **kwargs) -> str:
        self.events.append((event, input_data, output_data, kwargs))
        return event


class RecordingSMSBackend(BaseSMSBackend):
    """Fake SMS backend capturing dispatched OTP messages."""

    messages: list[tuple[str, str]] = []

    def send_sms(self, to: str, message: str, **kwargs) -> bool:
        self.__class__.messages.append((to, message))
        return True


class TestUnifiedOTPService:
    """Verify channel switching, hashing, cache throttling, and log adapters."""

    def test_send_and_verify_email_otp(self, mailoutbox):
        """OTPService routes channel='email' through EmailService and verifies via HMAC."""
        # Arrange
        cache.clear()
        adapter = RecordingOTPLogAdapter()
        service = OTPService(log_adapter=adapter)

        # Act
        send_out = service.send_otp(
            OTPSendInput(
                identifier="Alice@Example.com",
                channel="email",
                purpose="login",
                namespace="test_otp",
                length=6,
                expiry_seconds=300,
            ),
            existence_checker=lambda ident, ch: ident == "alice@example.com",
            email_backend_class=LocMemEmailBackend,
            email_mock=False,
        )

        # Assert dispatch
        assert send_out.success is True
        assert send_out.status == "sent"
        assert len(mailoutbox) == 1
        body = mailoutbox[0].body
        code = "".join(ch for ch in body.split("expires")[0] if ch.isdigit())
        assert len(code) == 6
        assert adapter.events[0][0] == "otp_sent"

        # Act: wrong code first, then valid code
        bad_verify = service.verify_otp(
            OTPVerifyInput(
                identifier="alice@example.com",
                code="000000",
                namespace="test_otp",
            )
        )
        assert bad_verify.valid is False

        ok_verify = service.verify_otp(
            OTPVerifyInput(
                identifier="alice@example.com",
                code=code,
                namespace="test_otp",
            )
        )
        assert ok_verify.valid is True
        assert adapter.events[-1][0] == "otp_verified"

        # Replay fails cleanly
        replay = service.verify_otp(
            OTPVerifyInput(
                identifier="alice@example.com",
                code=code,
                namespace="test_otp",
            )
        )
        assert replay.valid is False
        assert "expired" in replay.message.lower()

    def test_send_sms_otp_and_attempt_throttling(self):
        """OTPService routes channel='phone' through SMSService and locks after max_attempts."""
        # Arrange
        cache.clear()
        RecordingSMSBackend.messages = []
        service = OTPService()

        # Act
        send_out = service.send_otp(
            OTPSendInput(
                identifier="+15551234567",
                channel="phone",
                purpose="signup",
                namespace="test_sms_otp",
                max_attempts=2,
            ),
            sms_backend_class=RecordingSMSBackend,
            sms_mock=False,
        )

        # Assert
        assert send_out.success is True
        assert len(RecordingSMSBackend.messages) == 1
        sent_to, sent_body = RecordingSMSBackend.messages[0]
        assert sent_to == "+15551234567"
        code = "".join(ch for ch in sent_body.split("expires")[0] if ch.isdigit())

        # Exhaust attempts
        for _ in range(2):
            res = service.verify_otp(
                OTPVerifyInput(
                    identifier="+15551234567",
                    code="999999",
                    namespace="test_sms_otp",
                    max_attempts=2,
                )
            )
            assert res.valid is False

        throttled = service.verify_otp(
            OTPVerifyInput(
                identifier="+15551234567",
                code=code,
                namespace="test_sms_otp",
                max_attempts=2,
            )
        )
        assert throttled.valid is False
        assert "Too many failed attempts" in throttled.message

    def test_unsupported_channel_and_missing_user_fail_gracefully(self):
        """Unsupported channel or failed existence_checker records otp_failed."""
        # Arrange
        adapter = RecordingOTPLogAdapter()
        service = OTPService(log_adapter=adapter)

        # Act
        bad_ch = service.send_otp(
            OTPSendInput(identifier="a@b.com", channel="carrier_pigeon")
        )
        missing_user = service.send_otp(
            OTPSendInput(identifier="nobody@b.com", channel="email", purpose="login"),
            existence_checker=lambda _ident, _ch: False,
        )

        # Assert
        assert bad_ch.success is False
        assert bad_ch.status == "failed"
        assert "Unsupported OTP delivery channel" in bad_ch.message
        assert missing_user.success is False
        assert "No user found" in missing_user.message
        assert [ev[0] for ev in adapter.events] == ["otp_failed", "otp_failed"]
        LoggingOTPServiceLogAdapter().record(
            "otp_sent", OTPSendInput("a@b.com", "email"), bad_ch
        )
