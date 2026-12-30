"""
Management command to re-queue failed or missing-file billing PDF renders.
"""

from typing import TYPE_CHECKING

from django.core.management.base import BaseCommand

from core.apps.billing import get_invoice_model, get_receipt_model
from core.apps.billing.constants import (
    BillingDocumentType,
    BillingInvoiceStatus,
)

if TYPE_CHECKING:
    from django.core.management.base import CommandParser

    from core.apps.billing.models_abstract import (
        AbstractBillingFinancialDocument,
        AbstractBillingInvoice,
        AbstractBillingReceipt,
    )

Invoice: type["AbstractBillingInvoice"] = get_invoice_model()
Receipt: type["AbstractBillingReceipt"] = get_receipt_model()


def _iter_candidates(
    doc_type: str,
    batch_size: int,
) -> list["AbstractBillingFinancialDocument"]:
    """
    Collect up to ``batch_size`` issued invoices and receipts to inspect for re-queue.
    """
    candidates: list["AbstractBillingFinancialDocument"] = []
    if doc_type in ("all", BillingDocumentType.INVOICE):
        candidates.extend(
            Invoice.objects.filter(
                status=BillingInvoiceStatus.ISSUED,
            ).only("pk", "document", "render_status")[:batch_size]
        )
    remaining = max(batch_size - len(candidates), 0)
    if remaining and doc_type in ("all", BillingDocumentType.RECEIPT):
        candidates.extend(
            Receipt.objects.only("pk", "document", "render_status")[:remaining]
        )
    return candidates


class Command(BaseCommand):
    """
    Re-queue async PDF rendering for failed or missing-file billing documents.
    """

    help = "Re-queue PDF rendering for failed or missing-file billing documents."

    def add_arguments(self, parser: "CommandParser") -> None:
        """
        Register CLI flags for filtering document type, batch size, and dry-run mode.
        """
        parser.add_argument(
            "--doc-type",
            choices=("all", BillingDocumentType.INVOICE, BillingDocumentType.RECEIPT),
            default="all",
            help="Limit re-queueing to invoices, receipts, or both (default: all).",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=100,
            help="Maximum number of documents to scan and re-queue (default: 100).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report matching documents without queuing Celery tasks.",
        )

    def handle(self, *args: object, **options: object) -> None:
        """
        Scan matching documents in the active schema and enqueue PDF render tasks.
        """
        doc_type = str(options["doc_type"])
        batch_size = int(options["batch_size"])
        dry_run = bool(options["dry_run"])

        queued = 0
        for doc in _iter_candidates(doc_type, batch_size):
            if not doc.needs_render_requeue():
                continue
            if not dry_run:
                doc.enqueue_render_document()
            queued += 1

        verb = "Would queue" if dry_run else "Queued"
        self.stdout.write(
            self.style.SUCCESS(f"{verb} PDF rendering for {queued} document(s).")
        )
