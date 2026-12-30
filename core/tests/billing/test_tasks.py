"""
Tests for billing async PDF rendering tasks, cron helper, admin action, and CLI.
"""

from datetime import datetime, timedelta, timezone
from io import StringIO
from unittest.mock import MagicMock, patch

import pytest
from celery.exceptions import Retry
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db import connection
from django.test import RequestFactory
from django.utils import timezone as dj_timezone
from django_tenants.utils import schema_context

from core.apps.billing import get_invoice_model
from core.apps.billing.admin import InvoiceAdmin
from core.apps.billing.constants import (
    BillingDocumentType,
    BillingInvoiceStatus,
    BillingRenderStatus,
)
from core.apps.billing.factories import (
    DocumentSeriesFactory,
    InvoiceFactory,
    InvoiceTemplateFactory,
    ReceiptFactory,
)
from core.apps.billing.rendering import InvalidPayloadError, RenderEngineError
from core.apps.billing.tasks import (
    render_document,
    render_document_pdf,
    render_pending_documents,
)
from core.libraries.admin_settings.sites import private_admin_site

Invoice = get_invoice_model()


def _valid_invoice_payload(number: str = "INV/2026/001") -> dict[str, object]:
    """
    Build a minimal valid invoice payload dict using JSON-serializable primitives.
    """
    return {
        "schema_version": 1,
        "number": number,
        "issued_at": "2026-12-27T10:00:00+00:00",
        "due_date": "2027-01-26",
        "issuer": {
            "name": "Acme Corp",
            "address": {"line1": "1 Main St", "country": "US"},
            "email": "billing@acme.example",
        },
        "recipient": {
            "name": "Customer Ltd",
            "address": {"line1": "2 Market Rd", "country": "US"},
            "email": "ap@customer.example",
        },
        "currency": "USD",
        "locale": "en_US",
        "lines": [
            {
                "description": "Subscription",
                "quantity": "1",
                "unit_price": "100.00",
                "taxes": [],
            }
        ],
        "taxes": [],
        "totals": {
            "subtotal": "100.00",
            "tax_total": "0.00",
            "grand_total": "100.00",
        },
    }


def _valid_receipt_payload(number: str = "REC/2026/001") -> dict[str, object]:
    """
    Build a minimal valid receipt payload dict using JSON-serializable primitives.
    """
    return {
        "schema_version": 1,
        "number": number,
        "issued_at": "2026-12-27T10:00:00+00:00",
        "paid_at": "2026-12-27T10:00:00+00:00",
        "payment_ref": "pay-ref-1",
        "payment_method": "card",
        "issuer": {
            "name": "Acme Corp",
            "address": {"line1": "1 Main St", "country": "US"},
            "email": "billing@acme.example",
        },
        "recipient": {
            "name": "Customer Ltd",
            "address": {"line1": "2 Market Rd", "country": "US"},
            "email": "ap@customer.example",
        },
        "currency": "USD",
        "locale": "en_US",
        "amount_paid": "100.00",
    }


def _make_invoice(
    *,
    number_prefix: str = "INV/2026/",
    status: str = BillingInvoiceStatus.ISSUED,
    issued_at: datetime | None = None,
    payload: dict[str, object] | None = None,
):
    """
    Create an invoice with a simple template and slash-containing series prefix.
    """
    series = DocumentSeriesFactory(doc_type="invoice", prefix=number_prefix)
    template = InvoiceTemplateFactory(
        interface_type="invoice",
        template="<html><body>{{ doc.number }}</body></html>",
    )
    return InvoiceFactory(
        series=series,
        template=template,
        status=status,
        issued_at=issued_at or dj_timezone.now(),
        payload=payload if payload is not None else _valid_invoice_payload(),
    )


@pytest.mark.django_db
class TestRenderDocument:
    """
    Verify core ``render_document`` behavior, idempotency, path, and error policy.
    """

    def test_render_document_stores_pdf_under_tenant_pk_path(self) -> None:
        """
        Store PDF bytes under ``{schema}/billing/invoices/{year}/{pk}.pdf`` without number.
        """
        invoice = _make_invoice(
            number_prefix="INV/2026/",
            issued_at=datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc),
        )
        schema_name = connection.schema_name

        with patch(
            "core.apps.billing.models_abstract.generate_pdf",
            return_value=b"%PDF-1.4 fake",
        ) as mock_gen:
            rendered = render_document(BillingDocumentType.INVOICE, str(invoice.pk))

        invoice.refresh_from_db()
        assert rendered is True
        assert mock_gen.call_count == 1
        assert invoice.render_status == BillingRenderStatus.READY
        assert invoice.render_error == ""
        assert (
            invoice.document.name
            == f"{schema_name}/billing/invoices/2026/{invoice.pk}.pdf"
        )
        assert "/" not in invoice.document.name.split("/")[-1]
        assert invoice.document.storage.exists(invoice.document.name)

    def test_document_upload_to_is_overrideable_via_class_attribute(self) -> None:
        """
        Overriding ``DOCUMENT_UPLOAD_TO`` changes the resolved upload path.
        """
        invoice = _make_invoice()

        def custom_upload_to(instance, filename: str) -> str:
            return f"custom-root/{instance.DOC_TYPE}/{filename}"

        with (
            patch.object(Invoice, "DOCUMENT_UPLOAD_TO", staticmethod(custom_upload_to)),
            patch(
                "core.apps.billing.models_abstract.generate_pdf",
                return_value=b"%PDF-1.4 custom",
            ),
        ):
            rendered = render_document(BillingDocumentType.INVOICE, str(invoice.pk))

        invoice.refresh_from_db()
        assert rendered is True
        assert invoice.document.name == f"custom-root/invoice/{invoice.pk}.pdf"

    def test_render_document_twice_is_idempotent(self) -> None:
        """
        Second invocation skips regeneration and keeps the single existing PDF file.
        """
        invoice = _make_invoice()

        with patch(
            "core.apps.billing.models_abstract.generate_pdf",
            return_value=b"%PDF-1.4 once",
        ) as mock_gen:
            first = render_document(BillingDocumentType.INVOICE, str(invoice.pk))
            invoice.refresh_from_db()
            first_path = invoice.document.name
            second = render_document(BillingDocumentType.INVOICE, str(invoice.pk))

        invoice.refresh_from_db()
        assert first is True
        assert second is True
        assert mock_gen.call_count == 1
        assert invoice.document.name == first_path

    def test_render_document_skips_non_issued_invoice(self) -> None:
        """
        Draft and void invoices are skipped without generating or storing a PDF.
        """
        invoice = _make_invoice(status=BillingInvoiceStatus.DRAFT)

        with patch("core.apps.billing.models_abstract.generate_pdf") as mock_gen:
            rendered = render_document(BillingDocumentType.INVOICE, str(invoice.pk))

        invoice.refresh_from_db()
        assert rendered is False
        assert mock_gen.call_count == 0
        assert invoice.render_status == BillingRenderStatus.PENDING
        assert not invoice.document.name

    def test_render_document_missing_id_returns_false(self) -> None:
        """
        Missing document ID logs a warning and returns ``False`` cleanly.
        """
        rendered = render_document(
            BillingDocumentType.INVOICE,
            "00000000-0000-0000-0000-000000000000",
        )

        assert rendered is False

    def test_render_document_permanent_error_marks_failed(self) -> None:
        """
        Permanent payload/template errors immediately set ``failed`` and short reason.
        """
        invoice = _make_invoice(payload={"schema_version": 1})

        with patch(
            "core.apps.billing.models_abstract.generate_pdf",
            side_effect=InvalidPayloadError("bad payload"),
        ):
            rendered = render_document(BillingDocumentType.INVOICE, str(invoice.pk))

        invoice.refresh_from_db()
        assert rendered is False
        assert invoice.render_status == BillingRenderStatus.FAILED
        assert "bad payload" in invoice.render_error
        assert not invoice.document.name


@pytest.mark.django_db
class TestRenderDocumentTask:
    """
    Verify Celery task retry behavior, exhaustion, and two-tenant isolation.
    """

    def test_task_retries_transient_error_with_backoff(self) -> None:
        """
        Transient engine errors trigger ``self.retry`` while attempts remain.
        """
        invoice = _make_invoice()

        with (
            patch(
                "core.apps.billing.models_abstract.generate_pdf",
                side_effect=RenderEngineError("weasyprint timeout"),
            ),
            patch.object(
                render_document_pdf,
                "retry",
                side_effect=Retry("retry"),
            ) as mock_retry,
        ):
            render_document_pdf.push_request(retries=0)
            try:
                with pytest.raises(Retry):
                    render_document_pdf.run(
                        BillingDocumentType.INVOICE, str(invoice.pk)
                    )
            finally:
                render_document_pdf.pop_request()

        invoice.refresh_from_db()
        assert mock_retry.call_count == 1
        assert mock_retry.call_args.kwargs["countdown"] == 30
        assert invoice.render_status == BillingRenderStatus.PENDING
        assert not invoice.document.name

    def test_task_marks_failed_after_max_retries(self) -> None:
        """
        After exhausting retries, task marks ``failed`` and leaves document unchanged.
        """
        invoice = _make_invoice()
        original_total = invoice.grand_total

        with patch(
            "core.apps.billing.models_abstract.generate_pdf",
            side_effect=RenderEngineError("persistent crash"),
        ):
            render_document_pdf.push_request(retries=render_document_pdf.max_retries)
            try:
                result = render_document_pdf.run(
                    BillingDocumentType.INVOICE, str(invoice.pk)
                )
            finally:
                render_document_pdf.pop_request()

        invoice.refresh_from_db()
        assert result is False
        assert invoice.render_status == BillingRenderStatus.FAILED
        assert "persistent crash" in invoice.render_error
        assert not invoice.document.name
        assert invoice.grand_total == original_total

    def test_task_runs_in_correct_tenant_schema(self, second_tenant) -> None:
        """
        Dispatching with ``_schema_name`` headers renders only the target tenant's row.
        """
        inv_a = _make_invoice()
        with schema_context(second_tenant.schema_name):
            inv_b = _make_invoice()

        with patch(
            "core.apps.billing.models_abstract.generate_pdf",
            return_value=b"%PDF-1.4 tenant-b",
        ):
            render_document_pdf.apply(
                args=(BillingDocumentType.INVOICE, str(inv_b.pk)),
                headers={"_schema_name": second_tenant.schema_name},
            )

        inv_a.refresh_from_db()
        assert inv_a.render_status == BillingRenderStatus.PENDING
        assert not inv_a.document.name

        with schema_context(second_tenant.schema_name):
            inv_b.refresh_from_db()
            assert inv_b.render_status == BillingRenderStatus.READY
            assert inv_b.document.name.startswith(
                f"{second_tenant.schema_name}/billing/invoices/"
            )

    def test_enqueue_render_document_dispatches_on_commit(self, run_on_commit) -> None:
        """
        Model helper ``enqueue_render_document()`` queues the task after commit.
        """
        invoice = _make_invoice()

        with (
            patch(
                "core.apps.billing.models_abstract.generate_pdf",
                return_value=b"%PDF-1.4 queued",
            ),
            patch("core.apps.billing.tasks.render_document_pdf.apply_async") as mock_q,
            run_on_commit() as callbacks,
        ):
            invoice.enqueue_render_document(
                idempotency_key=f"test-enqueue-{invoice.pk}"
            )

        assert len(callbacks) == 1
        assert mock_q.call_count == 1
        assert mock_q.call_args.kwargs["kwargs"] == {
            "doc_type": BillingDocumentType.INVOICE,
            "doc_id": str(invoice.pk),
        }


@pytest.mark.django_db
class TestPendingCronAndRecovery:
    """
    Verify cron-style batch rendering, admin re-queue action, and management command.
    """

    def test_render_pending_documents_without_celery(self) -> None:
        """
        Batch helper renders old pending docs directly and skips recent or draft rows.
        """
        old_time = dj_timezone.now() - timedelta(minutes=10)
        old_invoice = _make_invoice(issued_at=old_time)
        recent_invoice = _make_invoice(issued_at=dj_timezone.now())
        draft_invoice = _make_invoice(
            status=BillingInvoiceStatus.DRAFT, issued_at=old_time
        )
        old_receipt = ReceiptFactory(
            issued_at=old_time,
            payload=_valid_receipt_payload(),
        )

        with patch(
            "core.apps.billing.models_abstract.generate_pdf",
            return_value=b"%PDF-1.4 batch",
        ):
            stats = render_pending_documents(batch_size=10, min_age_seconds=300)

        old_invoice.refresh_from_db()
        recent_invoice.refresh_from_db()
        draft_invoice.refresh_from_db()
        old_receipt.refresh_from_db()
        assert stats == {"total": 2, "ready": 2, "failed": 0}
        assert old_invoice.render_status == BillingRenderStatus.READY
        assert old_receipt.render_status == BillingRenderStatus.READY
        assert recent_invoice.render_status == BillingRenderStatus.PENDING
        assert draft_invoice.render_status == BillingRenderStatus.PENDING

    def test_admin_requeue_action_queues_only_failed_or_missing(self) -> None:
        """
        Admin action enqueues failed and missing-file rows and skips valid ready docs.
        """
        ready = _make_invoice()
        ready.document.save(f"{ready.pk}.pdf", ContentFile(b"%PDF-1.4 ok"), save=False)
        ready.render_status = BillingRenderStatus.READY
        ready.save(update_fields=["document", "render_status", "modified"])

        failed = _make_invoice()
        failed.render_status = BillingRenderStatus.FAILED
        failed.save(update_fields=["render_status", "modified"])

        missing = _make_invoice()
        missing.document.save(
            f"{missing.pk}.pdf", ContentFile(b"%PDF-1.4 gone"), save=False
        )
        missing.render_status = BillingRenderStatus.READY
        missing.save(update_fields=["document", "render_status", "modified"])
        missing.document.storage.delete(missing.document.name)

        admin_instance = InvoiceAdmin(Invoice, private_admin_site)
        request = RequestFactory().post("/admin/billing/invoice/")
        request._messages = MagicMock()
        queryset = Invoice.objects.filter(pk__in=[ready.pk, failed.pk, missing.pk])

        with patch.object(Invoice, "enqueue_render_document") as mock_enqueue:
            admin_instance.requeue_render_action(request, queryset)

        assert mock_enqueue.call_count == 2

    def test_management_command_requeues_failed_and_missing(self) -> None:
        """
        CLI command re-queues failed and missing-file docs and supports ``--dry-run``.
        """
        failed = _make_invoice()
        failed.render_status = BillingRenderStatus.FAILED
        failed.save(update_fields=["render_status", "modified"])

        ready = _make_invoice()
        ready.document.save(f"{ready.pk}.pdf", ContentFile(b"%PDF-1.4 ok"), save=False)
        ready.render_status = BillingRenderStatus.READY
        ready.save(update_fields=["document", "render_status", "modified"])

        out = StringIO()
        with patch.object(Invoice, "enqueue_render_document") as mock_enqueue:
            call_command(
                "requeue_billing_renders",
                doc_type="invoice",
                dry_run=True,
                stdout=out,
            )
            assert mock_enqueue.call_count == 0
            assert "Would queue PDF rendering for 1 document(s)." in out.getvalue()

            out_live = StringIO()
            call_command(
                "requeue_billing_renders",
                doc_type="invoice",
                stdout=out_live,
            )
            assert mock_enqueue.call_count == 1
            assert "Queued PDF rendering for 1 document(s)." in out_live.getvalue()
