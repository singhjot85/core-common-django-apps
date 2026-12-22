"""Unit tests for core.services.auth_lockout."""

import pytest
from django.core.cache import cache

from core.services.auth_lockout import (
    AuthLockoutAttemptInput,
    AuthLockoutService,
    AuthUnlockInput,
    get_auth_lockout_service,
)
from core.services.auth_lockout.signals import (
    post_auth_lockout,
    post_auth_unlock,
    pre_auth_lockout,
    pre_auth_unlock,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


class TestAuthLockoutServiceUnits:
    """Verify AuthLockoutService attempt tracking, locking, callbacks, delivery, and unlock."""

    def test_contract_normalizes_identifier(self):
        """Emails are lowercased and valid phone numbers become E.164."""
        assert (
            AuthLockoutAttemptInput(identifier="  Alice@Example.COM ").identifier
            == "alice@example.com"
        )
        assert (
            AuthLockoutAttemptInput(identifier="+1 202 555 0123").identifier
            == "+12025550123"
        )

    def test_attempts_lock_deliver_and_unlock(self):
        """Exhausting max_attempts locks target, invokes on_lock/deliver, emits signals, and unlocks."""
        locked_calls: list[dict] = []
        unlocked_calls: list[dict] = []
        delivered: list[dict] = []
        signals_seen: list[str] = []

        def _pre_lock(**kw):
            signals_seen.append("pre_lock")

        def _post_lock(**kw):
            signals_seen.append("post_lock")

        def _pre_unlock(**kw):
            signals_seen.append("pre_unlock")

        def _post_unlock(**kw):
            signals_seen.append("post_unlock")

        pre_auth_lockout.connect(_pre_lock)
        post_auth_lockout.connect(_post_lock)
        pre_auth_unlock.connect(_pre_unlock)
        post_auth_unlock.connect(_post_unlock)
        try:
            svc = get_auth_lockout_service()
            first = svc.record_failed_attempt(
                AuthLockoutAttemptInput(
                    identifier="bob@example.com",
                    namespace="auth_unit",
                    max_attempts=2,
                )
            )
            assert first.remaining_attempts == 1
            assert first.is_locked is False

            second = svc.record_failed_attempt(
                AuthLockoutAttemptInput(
                    identifier="bob@example.com",
                    namespace="auth_unit",
                    max_attempts=2,
                ),
                on_lock=lambda **kw: locked_calls.append(kw)
                or {"recipient_email": "bob@example.com"},
                deliver=True,
                delivery_callable=lambda **kw: delivered.append(kw),
                delivery_kwargs={"template_key": "account_unlock"},
            )
            assert second.remaining_attempts == 0
            assert second.is_locked is True
            assert second.unlock_token
            assert AuthLockoutService.is_locked(
                "bob@example.com", namespace="auth_unit"
            )
            assert len(locked_calls) == 1
            assert len(delivered) == 1
            assert delivered[0]["recipient_email"] == "bob@example.com"
            assert delivered[0]["template_key"] == "account_unlock"

            unlock_out = svc.verify_and_unlock(
                AuthUnlockInput(token=second.unlock_token, namespace="auth_unit"),
                on_unlock=lambda **kw: unlocked_calls.append(kw),
            )
            assert unlock_out.success is True
            assert unlock_out.identifier == "bob@example.com"
            assert len(unlocked_calls) == 1
            assert not AuthLockoutService.is_locked(
                "bob@example.com", namespace="auth_unit"
            )
            assert signals_seen == [
                "pre_lock",
                "post_lock",
                "pre_unlock",
                "post_unlock",
            ]

            # Reusing token fails
            replay = svc.verify_and_unlock(
                AuthUnlockInput(token=second.unlock_token, namespace="auth_unit")
            )
            assert replay.success is False
        finally:
            pre_auth_lockout.disconnect(_pre_lock)
            post_auth_lockout.disconnect(_post_lock)
            pre_auth_unlock.disconnect(_pre_unlock)
            post_auth_unlock.disconnect(_post_unlock)

    def test_deliver_without_callable_raises(self):
        """deliver=True without a callable delivery_callable fails fast."""
        svc = get_auth_lockout_service()
        with pytest.raises(RuntimeError, match="Delivery provider is not valid"):
            svc.lock(
                AuthLockoutAttemptInput(identifier="x@y.com", namespace="auth_err"),
                deliver=True,
                delivery_callable=None,
            )

    def test_invalid_contracts_raise(self):
        """Passing wrong contract types raises RuntimeError."""
        svc = get_auth_lockout_service()
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            svc.record_failed_attempt({})
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            svc.lock({})
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            svc.verify_and_unlock({})
