"""Unit tests for split PaymentChargeService and PaymentRefundService."""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.exceptions import ImproperlyConfigured

from core.services import get_payment_charge_service, get_payment_refund_service
from core.services.payments import (
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
)
from core.services.payments.backends import BasePaymentBackend, ConsolePaymentBackend
from core.services.registry import service_log_registry


class FailingPaymentBackend(BasePaymentBackend):
    """Fake payment backend raising errors for charge and refund."""

    def charge(self, amount: Decimal, currency: str, source: str, **kwargs) -> dict:
        raise RuntimeError("Gateway unreachable")

    def refund(
        self, transaction_id: str, amount: Decimal | None = None, **kwargs
    ) -> dict:
        raise RuntimeError("Refund rejected")


class _StubPaymentLogModel:
    """In-memory log model capturing payloads passed through record_service_log_task."""

    records: list[tuple[dict, dict, dict]] = []

    @classmethod
    def record_service_log(cls, input_data: dict, output: dict, **log_fields):
        cls.records.append((input_data, output, log_fields))
        return SimpleNamespace(pk=f"log-{len(cls.records)}")


@pytest.mark.django_db
class TestPaymentServices:
    """Verify PaymentChargeService, PaymentRefundService, JSON serialization, and log redaction."""

    def test_charge_input_serializes_decimal_and_normalizes_currency(self):
        """Decimal amount serializes to string and currency is uppercased."""
        inp = PaymentChargeInput(
            amount=Decimal("12.34"), currency=" eur ", source=" tok "
        )
        assert inp.currency == "EUR"
        assert inp.source == "tok"
        assert inp.to_dict()["amount"] == "12.34"

    def test_charge_and_refund_with_console_backend_and_log_redaction(
        self, run_on_commit, monkeypatch
    ):
        """Charge and refund persist via registered log model with source redacted on charge."""
        _StubPaymentLogModel.records = []
        monkeypatch.setitem(
            service_log_registry._registry,
            "test.paymentlog",
            _StubPaymentLogModel,
        )

        with run_on_commit():
            charge_out = get_payment_charge_service().charge(
                PaymentChargeInput(amount=Decimal("25.50"), source="tok_secret"),
                backend_class=ConsolePaymentBackend,
                default_currency="eur",
                log_key="test.paymentlog",
            )
            refund_out = get_payment_refund_service().refund(
                PaymentRefundInput(
                    transaction_id=charge_out.transaction_id,
                    amount=Decimal("10.00"),
                ),
                backend_class=ConsolePaymentBackend,
                default_currency="eur",
                log_key="test.paymentlog",
            )

        assert isinstance(charge_out, PaymentChargeOutput)
        assert charge_out.success is True
        assert charge_out.currency == "EUR"
        assert charge_out.gateway == "ConsolePaymentBackend"

        assert isinstance(refund_out, PaymentRefundOutput)
        assert refund_out.success is True
        assert refund_out.refund_id.startswith("mock_ref_")

        assert len(_StubPaymentLogModel.records) == 2
        charge_in, charge_res, _ = _StubPaymentLogModel.records[0]
        assert charge_in["source"] != "tok_secret"
        assert charge_in["source"] == "default"
        assert charge_in["amount"] == "25.50"
        assert charge_res["transaction_id"] == charge_out.transaction_id
        refund_in, refund_res, _ = _StubPaymentLogModel.records[1]
        assert refund_in["amount"] == "10.00"
        assert refund_res["refund_id"] == refund_out.refund_id

    def test_exception_isolation_and_validation_errors(self):
        """Backend failures return failed outputs; missing backend or unknown log_key raises."""
        charge_out = get_payment_charge_service().charge(
            PaymentChargeInput(amount=Decimal("99.00")),
            backend_class=FailingPaymentBackend,
        )
        assert charge_out.success is False
        assert "Gateway unreachable" in charge_out.message

        refund_out = get_payment_refund_service().refund(
            PaymentRefundInput(transaction_id="tx_fail", amount=Decimal("9.00")),
            backend_class=FailingPaymentBackend,
        )
        assert refund_out.success is False
        assert "Refund rejected" in refund_out.message

        with pytest.raises(ValueError, match="backend_class must be provided"):
            get_payment_charge_service().charge(
                PaymentChargeInput(amount=Decimal("1.00")),
                backend_class=None,
            )

        with pytest.raises(ImproperlyConfigured, match="Unknown service log key"):
            get_payment_charge_service().charge(
                PaymentChargeInput(amount=Decimal("1.00")),
                backend_class=ConsolePaymentBackend,
                log_key="unknown.log",
            )
