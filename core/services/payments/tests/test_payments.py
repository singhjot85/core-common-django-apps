"""
Unit tests for domain-agnostic core.services.payments service, contracts, adapters, and backends.
"""

from decimal import Decimal
from types import SimpleNamespace

from core.services import get_payment_service
from core.services.payments import (
    LoggingPaymentServiceLogAdapter,
    MockPaymentService,
    PaymentChargeInput,
    PaymentChargeOutput,
    PaymentRefundInput,
    PaymentRefundOutput,
    PaymentService,
    PaymentServiceLogAdapter,
)
from core.services.payments.backends import BasePaymentBackend, ConsolePaymentBackend


class RecordingPaymentLogAdapter(PaymentServiceLogAdapter):
    """Test adapter recording every payment charge/refund invocation in memory."""

    def __init__(self) -> None:
        self.events: list[tuple[str, object, object, dict]] = []

    def _record(self, operation: str, input_data, output_data, **kwargs) -> str:
        self.events.append((operation, input_data, output_data, kwargs))
        return getattr(output_data, "transaction_id", "")


class FailingPaymentBackend(BasePaymentBackend):
    """Fake payment backend raising errors for charge and refund."""

    def charge(self, amount: Decimal, currency: str, source: str, **kwargs) -> dict:
        raise RuntimeError("Gateway unreachable")

    def refund(
        self, transaction_id: str, amount: Decimal | None = None, **kwargs
    ) -> dict:
        raise RuntimeError("Refund rejected")


class CredentialedPaymentBackend(BasePaymentBackend):
    """Fake payment backend accepting API secret from Integration credentials."""

    def __init__(self, api_secret: str = "") -> None:
        self.api_secret = api_secret

    def charge(self, amount: Decimal, currency: str, source: str, **kwargs) -> dict:
        return {
            "success": self.api_secret == "sk_live_test",  # pragma: allowlist secret
            "transaction_id": "tx_cred_1",
        }

    def refund(
        self, transaction_id: str, amount: Decimal | None = None, **kwargs
    ) -> dict:
        return {"success": True, "refund_id": "ref_cred_1"}


class TestPaymentService:
    """Verify PaymentService, MockPaymentService, log adapters, and backends."""

    def test_charge_and_refund_with_console_backend(self):
        """PaymentService(mock=False) delegates charge/refund and records both via adapter."""
        # Arrange
        adapter = RecordingPaymentLogAdapter()
        service = PaymentService(mock=False, log_adapter=adapter)
        assert isinstance(service, PaymentService)

        # Act
        charge_out = service.charge(
            PaymentChargeInput(amount=Decimal("25.50"), source="tok_visa"),
            backend_class=ConsolePaymentBackend,
            default_currency="EUR",
        )
        refund_out = service.refund(
            PaymentRefundInput(
                transaction_id=charge_out.transaction_id,
                amount=Decimal("10.00"),
            ),
            backend_class=ConsolePaymentBackend,
            default_currency="EUR",
        )

        # Assert
        assert isinstance(charge_out, PaymentChargeOutput)
        assert charge_out.success is True
        assert charge_out.status == "succeded"
        assert charge_out.currency == "EUR"
        assert charge_out.gateway == "ConsolePaymentBackend"
        assert charge_out.transaction_id.startswith("mock_tx_")

        assert isinstance(refund_out, PaymentRefundOutput)
        assert refund_out.success is True
        assert refund_out.status == "succeded"
        assert refund_out.refund_id.startswith("mock_ref_")
        assert refund_out.transaction_id == charge_out.transaction_id
        assert len(adapter.events) == 2
        assert adapter.events[0][0] == "charge"
        assert adapter.events[1][0] == "refund"

    def test_default_without_integration_routes_to_mock_console_backend(self):
        """get_payment_service() without Integration returns MockPaymentService using ConsolePaymentBackend."""
        # Arrange
        service = get_payment_service()
        mock_service = MockPaymentService()
        assert isinstance(service, MockPaymentService)

        # Act
        charge_out = service.charge(
            PaymentChargeInput(amount=Decimal("5.00")),
            backend_class=FailingPaymentBackend,
        )
        refund_out = mock_service.refund(
            PaymentRefundInput(transaction_id="tx_123", amount=Decimal("5.00"))
        )

        # Assert
        assert charge_out.success is True
        assert charge_out.gateway == "ConsolePaymentBackend"
        assert refund_out.success is True
        assert refund_out.refund_id.startswith("mock_ref_")
        LoggingPaymentServiceLogAdapter().record(
            "refund", PaymentRefundInput(transaction_id="tx_123"), refund_out
        )

    def test_integration_credentials_injected_into_payment_backend(self):
        """Integration.credentials.details passes gateway keys to backend constructor."""
        fake_integration = SimpleNamespace(
            mock=False,
            credentials=SimpleNamespace(
                details={"api_secret": "sk_live_test"},  # pragma: allowlist secret
            ),
        )
        service = get_payment_service(integration=fake_integration)
        assert isinstance(service, PaymentService)

        charge_out = service.charge(
            PaymentChargeInput(amount=Decimal("12.00")),
            backend_class=CredentialedPaymentBackend,
        )
        assert charge_out.success is True
        assert charge_out.transaction_id == "tx_cred_1"

    def test_exception_isolation_for_charge_and_refund(self):
        """Gateway exceptions produce failed output contracts and invoke log adapter."""
        # Arrange
        adapter = RecordingPaymentLogAdapter()
        service = PaymentService(mock=False, log_adapter=adapter)

        # Act
        charge_out = service.charge(
            PaymentChargeInput(amount=Decimal("99.00")),
            backend_class=FailingPaymentBackend,
        )
        refund_out = service.refund(
            PaymentRefundInput(transaction_id="tx_fail", amount=Decimal("9.00")),
            backend_class=FailingPaymentBackend,
        )

        # Assert
        assert charge_out.success is False
        assert charge_out.status == "failed"
        assert "Gateway unreachable" in charge_out.message
        assert "RuntimeError" in charge_out.traceback

        assert refund_out.success is False
        assert refund_out.status == "failed"
        assert "Refund rejected" in refund_out.message
        assert "RuntimeError" in refund_out.traceback
        assert len(adapter.events) == 2
