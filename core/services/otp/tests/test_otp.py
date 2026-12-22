"""Unit tests for split OTP services: BaseOTPService, SendOTPService, VerifyOTPService, LockoutOTPService."""

import pytest
from django.core.cache import cache

from core.apps.users import get_otp_log_model
from core.services.otp import (
    BaseOTPService,
    LockoutAttemptInput,
    OTPChannelTypes,
    OTPVerifyInput,
    SendOTPInput,
    UnlockInput,
    get_lockout_otp_service,
    get_send_otp_service,
    get_verify_otp_service,
)
from core.services.otp.signals import (
    post_otp_deliver,
    post_otp_lockout,
    post_otp_send,
    post_otp_unlock,
    post_otp_verify,
    pre_otp_deliver,
    pre_otp_lockout,
    pre_otp_send,
    pre_otp_unlock,
    pre_otp_verify,
)

OTPLog = get_otp_log_model()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


class TestOTPContracts:
    """Verify normalization and strict channel validation on OTP contracts."""

    def test_send_input_rejects_sms_alias(self):
        """Only exact enum values 'phone' and 'email' are accepted."""
        with pytest.raises(ValueError, match="sms"):
            SendOTPInput(identifier="+12025550123", channel="sms")

    def test_send_input_normalizes_email_and_phone(self):
        """Email is lowercased and phone is formatted to E.164."""
        email_in = SendOTPInput(identifier="  Alice@Example.COM ", channel="email")
        assert email_in.identifier == "alice@example.com"
        assert email_in.channel is OTPChannelTypes.EMAIL

        phone_in = SendOTPInput(identifier="+1 202 555 0123", channel="phone")
        assert phone_in.identifier == "+12025550123"
        assert phone_in.channel is OTPChannelTypes.PHONE

    def test_cache_key_format(self):
        """BaseOTPService.cache_key builds schema:namespace[_suffix]:identifier keys."""
        key = BaseOTPService.cache_key(
            "alice@example.com", namespace="users_otp", suffix="ref"
        )
        assert key.endswith(":users_otp_ref:alice@example.com")


@pytest.mark.django_db
class TestSplitOTPServicesFlow:
    """Verify send -> verify -> auto-lockout -> unlock lifecycle with append-only logs."""

    def test_send_deliver_verify_and_redact_code_in_logs(self, run_on_commit):
        """SendOTPService delivers code, stores reference_id, and strips code from queued logs."""
        delivered: list[dict] = []
        signals_seen: list[str] = []

        def _on_pre_send(**kwargs):
            signals_seen.append("pre_send")

        def _on_post_send(**kwargs):
            signals_seen.append("post_send")

        def _on_pre_deliver(**kwargs):
            signals_seen.append("pre_deliver")

        def _on_post_deliver(**kwargs):
            signals_seen.append("post_deliver")

        def _on_pre_verify(**kwargs):
            signals_seen.append("pre_verify")

        def _on_post_verify(**kwargs):
            signals_seen.append("post_verify")

        pre_otp_send.connect(_on_pre_send)
        post_otp_send.connect(_on_post_send)
        pre_otp_deliver.connect(_on_pre_deliver)
        post_otp_deliver.connect(_on_post_deliver)
        pre_otp_verify.connect(_on_pre_verify)
        post_otp_verify.connect(_on_post_verify)
        try:
            with run_on_commit():
                send_out = get_send_otp_service().send(
                    SendOTPInput(
                        identifier="Alice@Example.com",
                        channel="email",
                        namespace="otp_test",
                        length=6,
                    ),
                    log_key="users.otplog",
                    deliver=True,
                    delivery_callable=lambda **kw: delivered.append(kw),
                    delivery_kwargs={"template_key": "otp_send"},
                )

            assert send_out.success is True
            assert len(send_out.code) == 6
            assert len(delivered) == 1
            assert delivered[0]["code"] == send_out.code
            assert delivered[0]["template_key"] == "otp_send"

            with run_on_commit():
                verify_out = get_verify_otp_service().verify(
                    OTPVerifyInput(
                        identifier="alice@example.com",
                        code=send_out.code,
                        namespace="otp_test",
                        lockout_namespace="otp_lock_test",
                    ),
                    log_key="users.otplog",
                )

            assert verify_out.valid is True
            assert verify_out.reference_id == send_out.reference_id
            assert signals_seen == [
                "pre_send",
                "post_send",
                "pre_deliver",
                "post_deliver",
                "pre_verify",
                "post_verify",
            ]

            # Replay fails as expired
            replay = get_verify_otp_service().verify(
                OTPVerifyInput(
                    identifier="alice@example.com",
                    code=send_out.code,
                    namespace="otp_test",
                    lockout_namespace="otp_lock_test",
                )
            )
            assert replay.valid is False
            assert replay.status == "expired"

            logs = list(
                OTPLog.objects.filter(reference_id=send_out.reference_id).order_by(
                    "created"
                )
            )
            assert [log.status for log in logs] == ["sent", "verified"]
        finally:
            pre_otp_send.disconnect(_on_pre_send)
            post_otp_send.disconnect(_on_post_send)
            pre_otp_deliver.disconnect(_on_pre_deliver)
            post_otp_deliver.disconnect(_on_post_deliver)
            pre_otp_verify.disconnect(_on_pre_verify)
            post_otp_verify.disconnect(_on_post_verify)

    def test_verify_auto_triggers_lockout_callback_delivery_and_unlock(self):
        """Repeated failed verifications automatically lock, call on_lock/deliver, and allow unlock."""
        lock_calls: list[dict] = []
        unlock_calls: list[dict] = []
        deliver_calls: list[dict] = []
        signals_seen: list[str] = []

        def _pre_lock(**kwargs):
            signals_seen.append("pre_lock")

        def _post_lock(**kwargs):
            signals_seen.append("post_lock")

        def _pre_unlock(**kwargs):
            signals_seen.append("pre_unlock")

        def _post_unlock(**kwargs):
            signals_seen.append("post_unlock")

        pre_otp_lockout.connect(_pre_lock)
        post_otp_lockout.connect(_post_lock)
        pre_otp_unlock.connect(_pre_unlock)
        post_otp_unlock.connect(_post_unlock)
        try:
            send_out = get_send_otp_service().send(
                SendOTPInput(
                    identifier="+12025550123",
                    channel="phone",
                    namespace="otp_lock_ns",
                    max_attempts=2,
                )
            )

            first = get_verify_otp_service().verify(
                OTPVerifyInput(
                    identifier="+12025550123",
                    code="000000",
                    namespace="otp_lock_ns",
                    max_attempts=2,
                    lockout_namespace="auth_lock_ns",
                ),
                on_lock=lambda **kw: lock_calls.append(kw) or {"extra": "yes"},
                deliver=True,
                delivery_callable=lambda **kw: deliver_calls.append(kw),
            )
            assert first.valid is False
            assert first.remaining_attempts == 1
            assert first.is_locked is False
            assert lock_calls == []

            second = get_verify_otp_service().verify(
                OTPVerifyInput(
                    identifier="+12025550123",
                    code="111111",
                    namespace="otp_lock_ns",
                    max_attempts=2,
                    lockout_namespace="auth_lock_ns",
                ),
                on_lock=lambda **kw: lock_calls.append(kw)
                or {"recipient_email": "u@e.com"},
                deliver=True,
                delivery_callable=lambda **kw: deliver_calls.append(kw),
            )
            assert second.valid is False
            assert second.remaining_attempts == 0
            assert second.is_locked is True
            assert len(lock_calls) == 1
            assert lock_calls[0]["reference_id"] == send_out.reference_id
            assert len(deliver_calls) == 1
            assert deliver_calls[0]["recipient_email"] == "u@e.com"
            assert get_lockout_otp_service().is_locked(
                "+12025550123", namespace="auth_lock_ns"
            )

            token = lock_calls[0]["unlock_token"]
            unlock_out = get_lockout_otp_service().verify_and_unlock(
                UnlockInput(token=token, namespace="auth_lock_ns"),
                on_unlock=lambda **kw: unlock_calls.append(kw),
            )
            assert unlock_out.success is True
            assert unlock_out.reference_id == send_out.reference_id
            assert len(unlock_calls) == 1
            assert not get_lockout_otp_service().is_locked(
                "+12025550123", namespace="auth_lock_ns"
            )
            assert signals_seen == [
                "pre_lock",
                "post_lock",
                "pre_unlock",
                "post_unlock",
            ]
        finally:
            pre_otp_lockout.disconnect(_pre_lock)
            post_otp_lockout.disconnect(_post_lock)
            pre_otp_unlock.disconnect(_pre_unlock)
            post_otp_unlock.disconnect(_post_unlock)

    def test_invalid_contract_raises_runtime_error(self):
        """Passing a non-contract object fails fast with RuntimeError."""
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            get_send_otp_service().send({})
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            get_verify_otp_service().verify({})
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            get_lockout_otp_service().record_failed_attempt({})
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            get_lockout_otp_service().verify_and_unlock({})

    def test_unlock_missing_or_unknown_token_fails_cleanly(self):
        """Empty or unknown unlock tokens return success=False without raising."""
        svc = get_lockout_otp_service()
        assert svc.verify_and_unlock(UnlockInput(token="")).success is False
        assert svc.verify_and_unlock(UnlockInput(token="unknown-tok")).success is False

    def test_lockout_redacts_sensitive_fields_in_log_calls(self, monkeypatch):
        """LockoutOTPService strips identifier, token, and unlock_token before queue_service_log."""
        captured: list[tuple] = []
        monkeypatch.setattr(
            "core.services.otp.service.lockout_otp.queue_service_log",
            lambda **kw: captured.append(kw),
        )
        svc = get_lockout_otp_service()
        lock_out = svc.lock_target(
            LockoutAttemptInput(
                identifier="secret@example.com",
                namespace="redact_ns",
                otp_namespace=None,
            )
        )
        assert lock_out.unlock_token
        assert captured[-1]["input_data"].identifier == ""
        assert captured[-1]["output"].unlock_token is None

        svc.verify_and_unlock(
            UnlockInput(token=lock_out.unlock_token, namespace="redact_ns")
        )
        assert captured[-1]["input_data"].token == ""
        assert captured[-1]["output"].identifier == ""
