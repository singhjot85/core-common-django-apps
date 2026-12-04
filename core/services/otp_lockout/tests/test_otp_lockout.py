"""
Unit tests for domain-agnostic core.services.otp_lockout service and contracts.
"""

import pytest
from django.core.cache import cache

from core.apps.users import get_user_model
from core.apps.users.factories import UserFactory
from core.services.otp import OTPService, OTPVerifyInput
from core.services.otp_lockout import (
    LockoutAttemptInput,
    LockoutTargetSpec,
    LoggingOTPLockoutServiceLogAdapter,
    OTPLockoutService,
    OTPLockoutServiceLogAdapter,
    UnlockInput,
)

User = get_user_model()


class RecordingLockoutLogAdapter(OTPLockoutServiceLogAdapter):
    """In-memory adapter capturing lockout and unlock events."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object, object]] = []

    def _record(self, event: str, input_data, output_data, **kwargs) -> str:
        self.events.append((event, input_data, output_data))
        return event


class TestOTPLockoutService:
    """Verify cache-backed attempt retention, caller-driven target locking, and unlock."""

    def test_attempt_tracking_without_target_model(self):
        """Cache retention works standalone without touching any database model."""
        # Arrange
        cache.clear()
        adapter = RecordingLockoutLogAdapter()
        service = OTPLockoutService(log_adapter=adapter)

        # Act
        res1 = service.record_failed_attempt(
            LockoutAttemptInput(
                identifier="Alice@Example.com",
                namespace="unit_auth",
                max_attempts=2,
            )
        )
        assert res1.remaining_attempts == 1
        assert res1.is_locked is False
        assert service.is_locked("alice@example.com", namespace="unit_auth") is False

        res2 = service.record_failed_attempt(
            LockoutAttemptInput(
                identifier="alice@example.com",
                namespace="unit_auth",
                max_attempts=2,
            )
        )
        assert res2.remaining_attempts == 0
        assert res2.is_locked is True
        assert service.is_locked("alice@example.com", namespace="unit_auth") is True
        assert [ev[0] for ev in adapter.events] == [
            "failed_attempt",
            "lockout_triggered",
        ]

        service.clear_attempts("alice@example.com", namespace="unit_auth")
        assert service.is_locked("alice@example.com", namespace="unit_auth") is False
        LoggingOTPLockoutServiceLogAdapter().record(
            "failed_attempt",
            LockoutAttemptInput(identifier="x"),
            res1,
        )

    @pytest.mark.django_db
    def test_caller_target_spec_locks_and_unlocks_model_and_clears_otp(self):
        """Caller-supplied LockoutTargetSpec toggles lock_field and clears OTP cache."""
        # Arrange
        cache.clear()
        user = UserFactory(
            username="lock_target",
            email="lock_target@example.com",
            is_active=True,
        )
        OTPService.set_otp_cache(
            "lock_target@example.com", "123456", timeout=300, namespace="unit_otp"
        )
        target = LockoutTargetSpec(
            model_name=f"{User._meta.app_label}.{User._meta.object_name}",
            lookup_fields=("username__iexact", "email__iexact"),
            lock_field="is_active",
            lock_value=False,
            unlock_value=True,
            identifier_fields=("username", "email"),
        )
        adapter = RecordingLockoutLogAdapter()
        service = OTPLockoutService(log_adapter=adapter)

        # Act: trigger lockout
        out = service.record_failed_attempt(
            LockoutAttemptInput(
                identifier="lock_target@example.com",
                namespace="unit_lock",
                max_attempts=1,
                target=target,
                otp_namespace="unit_otp",
            )
        )

        # Assert locked
        user.refresh_from_db()
        assert out.is_locked is True
        assert out.locked_record_pk == str(user.pk)
        assert out.unlock_token is not None
        assert user.is_active is False
        otp_check = OTPService().verify_otp(
            OTPVerifyInput(
                identifier="lock_target@example.com",
                code="123456",
                namespace="unit_otp",
            )
        )
        assert otp_check.valid is False

        # Act: unlock via token
        unlock_out = service.verify_and_unlock(
            UnlockInput(
                token=out.unlock_token,
                target=target,
                namespace="unit_lock",
            )
        )

        # Assert unlocked and token cannot be replayed
        user.refresh_from_db()
        assert unlock_out.success is True
        assert unlock_out.unlocked_record_pk == str(user.pk)
        assert user.is_active is True
        assert service.is_locked("lock_target", namespace="unit_lock") is False

        replay = service.verify_and_unlock(
            UnlockInput(token=out.unlock_token, target=target, namespace="unit_lock")
        )
        assert replay.success is False
