"""
Thin Celery task wrappers for asynchronous billing PDF rendering and delivery.
"""

import logging
from typing import TYPE_CHECKING

from celery import shared_task
from django.conf import settings
from django.db import connection

from core.apps.billing import app_settings, get_invoice_model, get_receipt_model
from core.apps.billing.constants import BillingDocumentType
from core.apps.billing.models_abstract import truncate_render_error
from core.apps.billing.rendering.exceptions import TRANSIENT_RENDER_ERRORS

if TYPE_CHECKING:
    from core.apps.billing.models_abstract import (
        AbstractBillingInvoice,
        AbstractBillingReceipt,
    )

LOGGER = logging.getLogger(__name__)

RENDER_TASK_PATH = "core.apps.billing.tasks.render_document_pdf"
SEND_EMAIL_TASK_PATH = "core.apps.billing.tasks.send_document_email"
MAX_RENDER_RETRIES = 3
BASE_RETRY_BACKOFF_SECONDS = 30
MAX_RETRY_BACKOFF_SECONDS = 300

Invoice: type["AbstractBillingInvoice"] = get_invoice_model()
Receipt: type["AbstractBillingReceipt"] = get_receipt_model()


def get_document_model(
    doc_type: str,
) -> type["AbstractBillingInvoice | AbstractBillingReceipt"]:
    """
    Resolve the swappable billing document model for ``doc_type``.
    """
    if doc_type == BillingDocumentType.INVOICE:
        return Invoice
    if doc_type == BillingDocumentType.RECEIPT:
        return Receipt
    raise ValueError(f"Unsupported billing document type: {doc_type}")


def get_retry_countdown(retries: int) -> int:
    """
    Compute capped exponential backoff seconds for retry attempt ``retries``.
    """
    return min(BASE_RETRY_BACKOFF_SECONDS * (2**retries), MAX_RETRY_BACKOFF_SECONDS)


def should_send_email_after_render(send_email: bool | None) -> bool:
    """
    Resolve auto-email dispatch precedence: runtime flag overrides app setting.
    """
    if send_email is not None:
        return bool(send_email)
    return bool(app_settings.AUTO_SEND_EMAIL_ON_RENDER)


def render_document(
    doc_type: str,
    doc_id: str,
    *,
    send_email: bool | None = None,
) -> bool:
    """
    Load one billing document and delegate rendering to its model method.
    """
    doc = get_document_model(doc_type).load_for_render(doc_id)
    if doc is None:
        LOGGER.warning(
            "billing.render missing doc_type=%s doc_id=%s schema=%s",
            doc_type,
            doc_id,
            connection.schema_name,
        )
        return False
    rendered = doc.render_document()
    if rendered and should_send_email_after_render(send_email):
        doc.enqueue_send_email()
    return rendered


@shared_task(
    bind=True,
    name=RENDER_TASK_PATH,
    queue=settings.CELERY_QUEUE_HEAVY,
    max_retries=MAX_RENDER_RETRIES,
    autoretry_for=(),
)
def render_document_pdf(
    self,
    doc_type: str,
    doc_id: str,
    send_email: bool | None = None,
) -> bool:
    """
    Tenant-aware Celery task that renders one billing document with backoff retries.
    """
    try:
        return render_document(doc_type, doc_id, send_email=send_email)
    except TRANSIENT_RENDER_ERRORS as exc:
        retries = self.request.retries
        if retries >= self.max_retries:
            doc = get_document_model(doc_type).load_for_render(doc_id)
            if doc is not None:
                doc.mark_render_failed(truncate_render_error(exc))
            LOGGER.error(
                "billing.render failed_exhausted doc_type=%s doc_id=%s schema=%s retries=%d",
                doc_type,
                doc_id,
                connection.schema_name,
                retries,
            )
            return False

        countdown = get_retry_countdown(retries)
        LOGGER.warning(
            "billing.render retrying doc_type=%s doc_id=%s schema=%s attempt=%d countdown=%ds",
            doc_type,
            doc_id,
            connection.schema_name,
            retries + 1,
            countdown,
        )
        raise self.retry(exc=exc, countdown=countdown) from exc


@shared_task(
    bind=True,
    name=SEND_EMAIL_TASK_PATH,
    queue=settings.CELERY_QUEUE_HEAVY,
    max_retries=MAX_RENDER_RETRIES,
    autoretry_for=(),
)
def send_document_email(self, doc_type: str, doc_id: str) -> bool:
    """
    Tenant-aware Celery task that delegates email delivery to the document model.
    """
    doc = get_document_model(doc_type).load_for_render(doc_id)
    if doc is None:
        LOGGER.warning(
            "billing.email missing doc_type=%s doc_id=%s schema=%s",
            doc_type,
            doc_id,
            connection.schema_name,
        )
        return False
    return doc.deliver_document_email()


def render_pending_documents(
    batch_size: int = 50,
    min_age_seconds: int = 300,
) -> dict[str, int]:
    """
    Render pending invoices and receipts older than ``min_age_seconds`` without Celery.
    """
    invoice_stats = Invoice.render_pending_documents(
        batch_size=batch_size,
        min_age_seconds=min_age_seconds,
    )
    remaining = max(batch_size - invoice_stats["total"], 0)
    receipt_stats = (
        Receipt.render_pending_documents(
            batch_size=remaining,
            min_age_seconds=min_age_seconds,
        )
        if remaining
        else {"total": 0, "ready": 0, "failed": 0}
    )
    return {
        key: invoice_stats[key] + receipt_stats[key]
        for key in ("total", "ready", "failed")
    }
