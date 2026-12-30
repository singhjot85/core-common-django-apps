"""
Tests for PaymentInfo receipt issuance (#213), email delivery task (#212),
``billing/utils.py`` orchestration helpers, and ``/send/`` API endpoints.
"""

from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.core.files.base import ContentFile
from django.test import override_settings

from core.apps.billing.constants import BillingRenderStatus
from core.apps.billing.factories import (
    DocumentSeriesFactory,
    InvoiceFactory,
    InvoiceTemplateFactory,
    PartyFactory,
    ReceiptFactory,
)
from core.apps.billing.schemas import PartyRefInput, PaymentInfo
from core.apps.billing.services import (
    BillingConflictError,
    BillingValidationError,
    issue_receipt,
    receipt_id_for_payment_ref,
)
from core.apps.billing.tasks import send_document_email, should_send_email_after_render
from core.apps.billing.utils import (
    generate_and_deliver_invoice,
    generate_and_deliver_receipt,
)
from core.services.billing import BillingHooks
from core.services.email import EmailInput, EmailOutput


@pytest.mark.django_db
class TestPaymentInfoReceiptIssuance:
    """
    Cover deterministic UUIDs, idempotent replay, currency, and overpayment rules.
    """

    def test_issue_receipt_from_payment_info_deterministic_and_idempotent(
        self, tenant_schema
    ) -> None:
        """
        Replaying the same ``payment_ref`` returns the existing receipt with the
        same deterministic ``uuid5`` primary key.
        """
        issuer = PartyFactory(name="Acme")
        recipient = PartyFactory(name="Buyer")
        series = DocumentSeriesFactory(doc_type="receipt", prefix="RCP-")
        template = InvoiceTemplateFactory(interface_type="receipt")
        info = PaymentInfo(
            payment_ref="pay_abc_123",
            amount=Decimal("250.00"),
            currency="INR",
            paid_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            payer=PartyRefInput(party_id=recipient.pk),
            payee=PartyRefInput(party_id=issuer.pk),
            series=series.pk,
            template=template.pk,
            lines=[
                {
                    "description": "Ride fare",
                    "quantity": "1",
                    "unit_price": "250.00",
                }
            ],
        )
        with patch("core.apps.billing.models_abstract.queue_task"):
            receipt_1, created_1 = issue_receipt(info)
            receipt_2, created_2 = issue_receipt(info)

        assert created_1 is True
        assert created_2 is False
        assert receipt_1.pk == receipt_id_for_payment_ref("pay_abc_123")
        assert receipt_2.pk == receipt_1.pk

    def test_issue_receipt_conflicting_payment_ref_raises_conflict(
        self, tenant_schema
    ) -> None:
        """
        Replaying an existing ``payment_ref`` with a different amount raises 409.
        """
        issuer = PartyFactory(name="Acme")
        recipient = PartyFactory(name="Buyer")
        series = DocumentSeriesFactory(doc_type="receipt", prefix="RCP-")
        template = InvoiceTemplateFactory(interface_type="receipt")
        base_kwargs = {
            "payment_ref": "pay_conflict_1",
            "currency": "INR",
            "paid_at": datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            "payer": PartyRefInput(party_id=recipient.pk),
            "payee": PartyRefInput(party_id=issuer.pk),
            "series": series.pk,
            "template": template.pk,
        }
        with patch("core.apps.billing.models_abstract.queue_task"):
            issue_receipt(PaymentInfo(amount=Decimal("100.00"), **base_kwargs))
            with pytest.raises(BillingConflictError):
                issue_receipt(PaymentInfo(amount=Decimal("200.00"), **base_kwargs))

    def test_issue_receipt_rejects_overpayment_and_currency_mismatch(
        self, tenant_schema
    ) -> None:
        """
        Linked invoice receipts reject overpayments and mismatched currencies (400).
        """
        issuer = PartyFactory(name="Acme")
        recipient = PartyFactory(name="Buyer")
        inv_series = DocumentSeriesFactory(doc_type="invoice", prefix="INV-")
        rcp_series = DocumentSeriesFactory(doc_type="receipt", prefix="RCP-")
        rcp_template = InvoiceTemplateFactory(interface_type="receipt")
        invoice = InvoiceFactory(
            series=inv_series,
            issuer=issuer,
            recipient=recipient,
            currency="INR",
            grand_total=Decimal("500.00"),
            payload={
                "schema_version": 1,
                "issuer": {
                    "name": "Acme",
                    "address": {"line1": "1 Main", "country": "IN"},
                },
                "recipient": {
                    "name": "Buyer",
                    "address": {"line1": "2 Main", "country": "IN"},
                },
            },
        )
        with patch("core.apps.billing.models_abstract.queue_task"):
            issue_receipt(
                PaymentInfo(
                    payment_ref="pay_partial_1",
                    amount=Decimal("300.00"),
                    currency="INR",
                    paid_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
                    invoice_id=invoice.pk,
                    series=rcp_series.pk,
                    template=rcp_template.pk,
                )
            )
            with pytest.raises(
                BillingValidationError, match="exceeds invoice remaining"
            ):
                issue_receipt(
                    PaymentInfo(
                        payment_ref="pay_over_2",
                        amount=Decimal("250.00"),
                        currency="INR",
                        paid_at=datetime(2026, 12, 1, 11, 0, tzinfo=UTC),
                        invoice_id=invoice.pk,
                        series=rcp_series.pk,
                        template=rcp_template.pk,
                    )
                )
            with pytest.raises(BillingValidationError, match="currency"):
                issue_receipt(
                    PaymentInfo(
                        payment_ref="pay_usd_3",
                        amount=Decimal("100.00"),
                        currency="USD",
                        paid_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
                        invoice_id=invoice.pk,
                        series=rcp_series.pk,
                        template=rcp_template.pk,
                    )
                )


@pytest.mark.django_db
class TestEmailPrecedenceAndTask:
    """
    Verify runtime-over-app-setting precedence and ``send_document_email`` guards.
    """

    def test_runtime_flag_overrides_app_setting(self) -> None:
        """
        Explicit runtime ``send_email`` takes precedence over ``AUTO_SEND_EMAIL_ON_RENDER``.
        """
        with override_settings(
            CORE_BILLING_SETTINGS={"AUTO_SEND_EMAIL_ON_RENDER": True}
        ):
            assert should_send_email_after_render(None) is True
            assert should_send_email_after_render(False) is False
        with override_settings(
            CORE_BILLING_SETTINGS={"AUTO_SEND_EMAIL_ON_RENDER": False}
        ):
            assert should_send_email_after_render(None) is False
            assert should_send_email_after_render(True) is True

    def test_send_document_email_skips_not_ready_and_sets_sent_at_on_ready(
        self, tenant_schema
    ) -> None:
        """
        Email task refuses pending docs and stamps ``sent_at`` once on ready docs.
        """
        invoice = InvoiceFactory(
            render_status=BillingRenderStatus.PENDING,
            payload={
                "schema_version": 1,
                "locale": "en-IN",
                "recipient": {"name": "Buyer", "email": "buyer@example.com"},
            },
        )
        assert send_document_email.run("invoice", str(invoice.pk)) is False
        invoice.refresh_from_db()
        assert invoice.sent_at is None

        invoice.document.save("inv.pdf", ContentFile(b"%PDF-1.4"), save=False)
        invoice.render_status = BillingRenderStatus.READY
        invoice.save(update_fields=["document", "render_status", "modified"])

        sent: list[EmailInput] = []
        with patch("core.services.billing.service.get_email_service") as mock_get_email:
            mock_get_email.return_value.send.side_effect = (
                lambda email, **_kw: sent.append(email)
                or EmailOutput(success=True, tracking_id="trk-1")
            )
            assert send_document_email.run("invoice", str(invoice.pk)) is True
            assert send_document_email.run("invoice", str(invoice.pk)) is True

        invoice.refresh_from_db()
        assert invoice.sent_at is not None
        assert len(sent) == 1

    def test_send_document_email_missing_email_is_noop(self, tenant_schema) -> None:
        """
        Missing recipient email skips cleanly without raising or setting ``sent_at``.
        """
        receipt = ReceiptFactory(
            render_status=BillingRenderStatus.READY,
            payload={
                "schema_version": 1,
                "locale": "en-IN",
                "recipient": {"name": "NoEmail"},
            },
        )
        receipt.document.save("rcp.pdf", ContentFile(b"%PDF-1.4"), save=False)
        receipt.save(update_fields=["document", "modified"])

        assert send_document_email.run("receipt", str(receipt.pk)) is False
        receipt.refresh_from_db()
        assert receipt.sent_at is None
        assert receipt.render_status == BillingRenderStatus.READY


@pytest.mark.django_db
class TestBillingUtilsAndSendEndpoint:
    """
    Verify ``generate_and_deliver_invoice/receipt`` and ``POST .../send/``.
    """

    def test_generate_and_deliver_invoice_uses_billing_service(
        self, tenant_schema
    ) -> None:
        """
        ``generate_and_deliver_invoice`` delegates issuance and delivery via hooks.
        """
        series = DocumentSeriesFactory(doc_type="invoice", prefix="INV-")
        template = InvoiceTemplateFactory(interface_type="invoice")
        captured: list[EmailInput] = []
        hooks = BillingHooks(
            render_document=lambda _doc: b"%PDF-1.4-inv",
            deliver_email=lambda email: captured.append(email)
            or EmailOutput(success=True, tracking_id="trk-inv"),
        )
        payload = {
            "series": str(series.pk),
            "template": str(template.pk),
            "issuer": {
                "name": "Acme",
                "address": {"line1": "1 Main", "country": "IN"},
            },
            "recipient": {
                "name": "Buyer",
                "email": "buyer@example.com",
                "address": {"line1": "2 Main", "country": "IN"},
            },
            "currency": "INR",
            "lines": [{"description": "Item", "quantity": "1", "unit_price": "100.00"}],
            "locale": "en-IN",
        }
        with patch("core.apps.billing.models_abstract.queue_task"):
            output = generate_and_deliver_invoice(
                payload,
                deliver_email=True,
                hooks=hooks,
            )
        assert output.success is True
        assert output.document.created is True
        assert len(captured) == 1
        assert captured[0].to == "buyer@example.com"
        assert captured[0].attachments[0].content == b"%PDF-1.4-inv"

    def test_generate_and_deliver_receipt_uses_billing_service(
        self, tenant_schema
    ) -> None:
        """
        ``generate_and_deliver_receipt`` accepts ``PaymentInfo`` and delivers.
        """
        issuer = PartyFactory(name="Acme")
        recipient = PartyFactory(name="Buyer", email="buyer@example.com")
        series = DocumentSeriesFactory(doc_type="receipt", prefix="RCP-")
        template = InvoiceTemplateFactory(interface_type="receipt")
        captured: list[EmailInput] = []
        hooks = BillingHooks(
            render_document=lambda _doc: b"%PDF-1.4-rcp",
            deliver_email=lambda email: captured.append(email)
            or EmailOutput(success=True, tracking_id="trk-rcp"),
        )
        info = PaymentInfo(
            payment_ref="pay_util_1",
            amount=Decimal("50.00"),
            currency="INR",
            paid_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
            payer=PartyRefInput(party_id=recipient.pk),
            payee=PartyRefInput(party_id=issuer.pk),
            series=series.pk,
            template=template.pk,
        )
        with patch("core.apps.billing.models_abstract.queue_task"):
            output = generate_and_deliver_receipt(
                info,
                deliver_email=True,
                hooks=hooks,
            )
        assert output.success is True
        assert len(captured) == 1
        assert captured[0].to == "buyer@example.com"

    def test_send_endpoint_queues_ready_and_rejects_pending(
        self, tenant_client, auth
    ) -> None:
        """
        ``POST /api/billing/invoices/{id}/send/`` queues ready docs and rejects pending.
        """
        client = auth(tenant_client)
        invoice = InvoiceFactory(render_status=BillingRenderStatus.PENDING)

        res_pending = client.post(f"/api/billing/invoices/{invoice.pk}/send/")
        assert res_pending.status_code == 409

        invoice.document.save("ready.pdf", ContentFile(b"%PDF-1.4"), save=False)
        invoice.render_status = BillingRenderStatus.READY
        invoice.save(update_fields=["document", "render_status", "modified"])

        with patch("core.apps.billing.models_abstract.queue_task") as mock_queue:
            res_ready = client.post(f"/api/billing/invoices/{invoice.pk}/send/")
        assert res_ready.status_code == 202
        mock_queue.assert_called_once()
