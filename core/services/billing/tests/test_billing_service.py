"""
Unit and contract tests for ``core.services.billing`` orchestration.
"""

from core.services import get_billing_service
from core.services.billing import (
    BillingDeliveryOptions,
    BillingDocumentResult,
    BillingHooks,
    BillingInput,
    BillingRecipient,
)
from core.services.email import EmailAttachment, EmailInput, EmailOutput


def _sample_doc(*, already_sent: bool = False) -> BillingDocumentResult:
    """
    Build a representative issued invoice summary for service tests.
    """
    return BillingDocumentResult(
        doc_type="invoice",
        doc_id="doc-1",
        number="INV-1",
        created=True,
        render_status="ready",
        currency="INR",
        total="118.00",
        already_sent=already_sent,
        pdf_filename="invoice-INV-1.pdf",
    )


class TestBillingService:
    """
    Verify issuance orchestration, multi-party delivery, attachments, and hooks.
    """

    def test_generate_without_delivery_skips_render_and_email(self) -> None:
        """
        When delivery is disabled, only issuance and ``on_issued`` execute.
        """
        events: list[str] = []
        hooks = BillingHooks(
            issue_document=lambda _inp: _sample_doc(),
            render_document=lambda _doc: events.append("render") or b"%PDF",
            on_issued=lambda _doc: events.append("issued"),
        )
        output = get_billing_service().generate_and_deliver(
            BillingInput(doc_type="invoice", payload={"currency": "INR"}, hooks=hooks)
        )
        assert output.success is True
        assert output.deliveries == []
        assert events == ["issued"]

    def test_generate_and_deliver_multiple_recipients_with_attachment(self) -> None:
        """
        Deliver attached PDF bytes to each valid recipient and skip blank emails.
        """
        sent: list[EmailInput] = []
        events: list[str] = []
        hooks = BillingHooks(
            issue_document=lambda _inp: _sample_doc(),
            render_document=lambda _doc: b"%PDF-1.4-test",
            deliver_email=lambda email: sent.append(email)
            or EmailOutput(success=True, tracking_id=f"trk-{len(sent)}"),
            on_issued=lambda _doc: events.append("issued"),
            on_rendered=lambda _doc, _bytes: events.append("rendered"),
            on_delivered=lambda _doc, _res: events.append("delivered"),
        )
        delivery = BillingDeliveryOptions(
            enabled=True,
            recipients=[
                BillingRecipient(email="buyer@example.com", role="recipient"),
                BillingRecipient(email="", role="cc"),
                BillingRecipient(email="finance@example.com", role="issuer"),
            ],
        )
        output = get_billing_service().generate_and_deliver(
            BillingInput(
                doc_type="invoice",
                payload={"currency": "INR"},
                delivery=delivery,
                hooks=hooks,
            )
        )
        assert output.success is True
        assert len(sent) == 2
        assert sent[0].attachments[0].filename == "invoice-INV-1.pdf"
        assert sent[0].attachments[0].content == b"%PDF-1.4-test"
        assert output.deliveries[1].skipped is True
        assert output.deliveries[1].skip_reason == "missing_email"
        assert events == ["issued", "rendered", "delivered"]

    def test_large_pdf_falls_back_to_signed_url(self) -> None:
        """
        Omit binary attachment and include signed URL when PDF exceeds size limit.
        """
        sent: list[EmailInput] = []
        hooks = BillingHooks(
            get_signed_url=lambda _doc: "https://storage.example.com/signed.pdf",
            deliver_email=lambda email: sent.append(email)
            or EmailOutput(success=True, tracking_id="trk-url"),
        )
        results = get_billing_service().deliver_existing(
            _sample_doc(),
            BillingDeliveryOptions(
                enabled=True,
                attach_pdf_max_bytes=5,
                recipients=[BillingRecipient(email="buyer@example.com")],
            ),
            pdf_bytes=b"1234567890",
            hooks=hooks,
        )
        assert len(sent) == 1
        assert sent[0].attachments == []
        assert "https://storage.example.com/signed.pdf" in sent[0].plain_body
        assert results[0].attached is False

    def test_already_sent_skips_all_recipients(self) -> None:
        """
        Prevent duplicate sends when ``already_sent`` is true.
        """
        sent: list[EmailInput] = []
        hooks = BillingHooks(
            deliver_email=lambda email: sent.append(email)
            or EmailOutput(success=True, tracking_id="never"),
        )
        results = get_billing_service().deliver_existing(
            _sample_doc(already_sent=True),
            BillingDeliveryOptions(
                enabled=True,
                recipients=[BillingRecipient(email="buyer@example.com")],
            ),
            hooks=hooks,
        )
        assert sent == []
        assert results[0].skipped is True
        assert results[0].skip_reason == "already_sent"

    def test_email_failure_does_not_fail_document(self) -> None:
        """
        Report failed recipient delivery without raising or failing orchestration.
        """
        failed_roles: list[str] = []
        hooks = BillingHooks(
            issue_document=lambda _inp: _sample_doc(),
            deliver_email=lambda _email: EmailOutput(
                success=False, tracking_id="trk-fail", message="smtp timeout"
            ),
            on_delivery_failed=lambda _doc, res: failed_roles.append(res.role),
        )
        output = get_billing_service().generate_and_deliver(
            BillingInput(
                doc_type="invoice",
                payload={},
                delivery=BillingDeliveryOptions(
                    enabled=True,
                    recipients=[
                        BillingRecipient(email="buyer@example.com", role="buyer")
                    ],
                ),
                hooks=hooks,
            )
        )
        assert output.success is True
        assert output.deliveries[0].success is False
        assert output.deliveries[0].error == "smtp timeout"
        assert failed_roles == ["buyer"]

    def test_email_input_normalizes_attachments_without_bytes(self) -> None:
        """
        Ensure ``EmailInput.to_dict()`` never embeds raw attachment bytes.
        """
        email_input = EmailInput(
            to="buyer@example.com",
            subject="Invoice",
            attachments=[
                EmailAttachment(
                    filename="inv.pdf",
                    content=b"secret-pdf-bytes",
                    mimetype="application/pdf",
                )
            ],
        )
        serialized = email_input.to_dict()
        assert serialized["attachments"] == [
            {
                "filename": "inv.pdf",
                "mimetype": "application/pdf",
                "size_bytes": len(b"secret-pdf-bytes"),
            }
        ]
