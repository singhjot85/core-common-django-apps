from decimal import Decimal
from unittest.mock import patch

import pytest

from core.apps.integrations.constants import IntegrationKeyChoices
from core.apps.integrations.factories import IntegrationFactory
from core.apps.integrations.payments.adapters import IntegrationPaymentServiceLogAdapter
from core.apps.integrations.payments.utils import charge_payment, refund_payment
from core.services import get_payment_service
from core.services.payments import (
    MockPaymentService,
    PaymentChargeInput,
    PaymentChargeOutput,
)


@pytest.mark.django_db
class TestPaymentsIntegration:
    @pytest.fixture(autouse=True)
    def payment_integration(self):
        return IntegrationFactory(
            integration_key=IntegrationKeyChoices.PAYMENT,
            label="Dev Mock Payment",
            mock=True,
        )

    def test_payment_service_mock_routing_and_facades(self):
        service = get_payment_service()
        assert isinstance(service, MockPaymentService)

        with patch("core.apps.integrations.payments.adapters.queue_task") as mock_queue:
            charge_out = charge_payment(amount=Decimal("49.99"), source="tok_test")
            assert charge_out.success is True
            assert charge_out.transaction_id.startswith("mock_tx_")

            refund_out = refund_payment(
                transaction_id=charge_out.transaction_id,
                amount=Decimal("49.99"),
            )
            assert refund_out.success is True
            assert refund_out.refund_id.startswith("mock_ref_")
            assert mock_queue.call_count == 2

    def test_payment_log_adapter_queues_task(self):
        adapter = IntegrationPaymentServiceLogAdapter()
        charge_in = PaymentChargeInput(amount=Decimal("15.00"), source="tok_1")
        charge_out = PaymentChargeOutput(
            success=True,
            transaction_id="tx_audit_1",
            amount="15.00",
            currency="USD",
            gateway="ConsolePaymentBackend",
            status="succeded",
            message="Charged",
        )
        with patch("core.apps.integrations.payments.adapters.queue_task") as mock_queue:
            adapter.record("charge", charge_in, charge_out)
            mock_queue.assert_called_once()
