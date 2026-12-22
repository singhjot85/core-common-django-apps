"""Tests for integrations_payments models, log registry, and helper facades."""

from decimal import Decimal

import pytest
from django.apps import apps as django_apps

from core.apps.integrations.payments.utils import charge_payment, refund_payment
from core.services.payments.backends import ConsolePaymentBackend
from core.services.registry import service_log_registry


@pytest.mark.django_db
class TestPaymentsIntegration:
    """Verify PaymentLog registration and charge/refund helper execution."""

    def test_payment_log_model_registered_when_app_installed(self):
        """IntegrationsPaymentsConfig registers payments.paymentlog when installed."""
        if not django_apps.is_installed("core.apps.integrations.payments"):
            pytest.skip("integrations_payments is not installed in sample_project")
        from core.apps.integrations.payments import (  # noqa: PLC0415
            get_payment_log_model,
        )

        assert (
            service_log_registry.get("payments.paymentlog") is get_payment_log_model()
        )

    def test_charge_and_refund_helpers_execute_backend(self):
        """charge_payment and refund_payment delegate to split payment services."""
        charge_out = charge_payment(
            amount=Decimal("49.99"),
            currency="usd",
            source="tok_secret_card",
            backend_class=ConsolePaymentBackend,
            log_key=None,
        )
        refund_out = refund_payment(
            transaction_id=charge_out.transaction_id,
            amount=Decimal("20.00"),
            currency="usd",
            backend_class=ConsolePaymentBackend,
            log_key=None,
        )

        assert charge_out.success is True
        assert charge_out.transaction_id.startswith("mock_tx_")
        assert charge_out.currency == "USD"
        assert refund_out.success is True
        assert refund_out.refund_id.startswith("mock_ref_")
        assert refund_out.currency == "USD"
