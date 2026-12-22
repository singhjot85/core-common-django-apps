"""Unit tests for core.services.logging and record_service_log_task."""

import dataclasses

import pytest
from django.core.exceptions import ImproperlyConfigured

from core.services.base import BaseServiceContract
from core.services.logging import queue_service_log
from core.services.tasks import record_service_log_task


@dataclasses.dataclass
class _DummyContract(BaseServiceContract):
    value: str = "ok"


@pytest.mark.django_db
class TestServiceLogging:
    """Verify queue_service_log validation and record_service_log_task failure modes."""

    def test_none_log_key_warns_and_skips(self, caplog):
        """Passing log_key=None logs a warning and returns without error."""
        queue_service_log(
            service="TestService",
            log_key=None,
            input_data=_DummyContract(),
            output=_DummyContract(),
            idempotency_key="k1",
        )
        assert "No log_key passed" in caplog.text

    def test_unknown_log_key_raises_improperly_configured(self):
        """Unregistered non-null log_key fails fast in both helper and task."""
        with pytest.raises(ImproperlyConfigured, match="Unknown service log key"):
            queue_service_log(
                service="TestService",
                log_key="nonexistent.log",
                input_data=_DummyContract(),
                output=_DummyContract(),
                idempotency_key="k2",
            )

        with pytest.raises(ImproperlyConfigured, match="Unknown service log key"):
            record_service_log_task("nonexistent.log", {}, {}, {})

    def test_invalid_contract_raises_runtime_error(self):
        """Non-BaseServiceContract arguments fail fast."""
        with pytest.raises(RuntimeError, match="input contract is invalid"):
            queue_service_log(
                service="TestService",
                log_key="users.otplog",
                input_data={},
                output=_DummyContract(),
                idempotency_key="k3",
            )
        with pytest.raises(RuntimeError, match="output contract is invalid"):
            queue_service_log(
                service="TestService",
                log_key="users.otplog",
                input_data=_DummyContract(),
                output={},
                idempotency_key="k4",
            )
