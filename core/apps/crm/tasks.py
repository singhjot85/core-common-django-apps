"""
Celery Beat periodic tasks and OCR processing helpers for CRM Customer Identifications.
"""

import logging
from typing import Any

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from core.apps.crm import app_settings, get_customer_identification_model
from core.apps.crm.constants import IdentityStatusChoices
from core.services import get_ocr_service
from core.services.ocr import InvalidDocumentError, OCRExtractionError

LOGGER = logging.getLogger(__name__)


def process_identification_record(identification) -> bool:
    """
    Execute OCR and verification pipeline for a single CustomerIdentification instance.

    Uses a single try-except-finally block with granular exception catching
    and unified final state persistence.

    Args:
        identification: CustomerIdentification instance with an attached document file.

    Returns:
        bool: True if verification succeeded, False otherwise.
    """
    if not identification.document:
        LOGGER.warning(
            "Identification %s has no document attached; skipping OCR.",
            identification.pk,
        )
        return False

    is_verified = False
    status_value = IdentityStatusChoices.VERIFICATION_FAILED.value
    details: dict[str, Any] = {}
    verified_on = None
    update_fields = ["status", "is_verified", "details", "modified"]

    try:
        with identification.document.open("rb") as doc_file:
            pdf_bytes = doc_file.read()

        ocr_service = get_ocr_service()
        result = ocr_service.process(
            ocr_service.INPUT_CONTRACT(
                pdf_bytes=pdf_bytes,
                doc_type=identification.type,
                dpi=int(app_settings.OCR_DPI),
                lang=str(app_settings.OCR_LANG),
                min_chars=int(app_settings.OCR_MIN_CHARS),
                mask_pii=bool(app_settings.OCR_MASK_PII),
                max_size=int(app_settings.OCR_MAX_DOCUMENT_SIZE),
                max_pages=int(app_settings.OCR_MAX_PAGE_COUNT),
            ),
            identification_id=str(identification.pk),
        )

        if result.error_code or not result.data:
            details = {"error": result.error_code or "no_data_extracted"}
            LOGGER.warning(
                "OCR failed identification=%s type=%s error_code=%s",
                identification.pk,
                result.document_type,
                result.error_code,
            )
        else:
            LOGGER.info(
                "OCR processed identification=%s type=%s confidence=%s",
                identification.pk,
                result.document_type,
                result.confidence,
            )
            status_value = IdentityStatusChoices.VERIFIED.value
            is_verified = True
            verified_on = timezone.now().date()
            details = result.data
            update_fields.append("verified_on")
            LOGGER.info(
                "Successfully verified identification %s (type=%s, confidence=%s)",
                identification.pk,
                identification.type,
                result.confidence,
            )
    except (InvalidDocumentError, OCRExtractionError) as exc:
        LOGGER.warning(
            "Document validation or OCR error for identification %s: %s",
            identification.pk,
            exc,
        )
        details = {"error": getattr(exc, "code", "document_error")}
    except (OSError, IOError) as exc:
        LOGGER.error(
            "Could not read document file for identification %s: %s",
            identification.pk,
            exc,
        )
        details = {"error": "file_read_error"}
    except Exception as exc:
        LOGGER.exception(
            "Unexpected error processing identification %s: %s",
            identification.pk,
            exc,
        )
        details = {"error": "unexpected_error"}
    finally:
        identification.status = status_value
        identification.is_verified = is_verified
        identification.details = details
        if verified_on is not None:
            identification.verified_on = verified_on
        identification.save(update_fields=list(set(update_fields)))

    return is_verified


@shared_task(
    bind=True,
    name="core.apps.crm.tasks.process_unverified_identifications",
    queue=settings.CELERY_QUEUE_SCHEDULED,
)
def process_unverified_identifications(self, batch_size: int = 50) -> dict[str, int]:
    """
    Periodic Celery Beat task to scan and process unverified identification documents.

    Queries pending or unverified CustomerIdentification records that have uploaded documents,
    and runs the OCR verification engine across them in batches.

    Args:
        batch_size (int): Maximum records to process per invocation. Defaults to 50.

    Returns:
        dict[str, int]: Summary count of processed, verified, and failed records.
    """
    CustomerIdentification = get_customer_identification_model()
    pending_records = (
        CustomerIdentification.available_objects.filter(
            status__in=[
                IdentityStatusChoices.PENDING.value,
                IdentityStatusChoices.UNVERIFIED.value,
            ],
            document__isnull=False,
        )
        .exclude(document="")
        .select_related("customer")[:batch_size]
    )

    stats = {"total": 0, "verified": 0, "failed": 0}
    for record in pending_records:
        stats["total"] += 1
        success = process_identification_record(record)
        if success:
            stats["verified"] += 1
        else:
            stats["failed"] += 1

    LOGGER.info(
        "Completed OCR cron batch: %s total, %s verified, %s failed.",
        stats["total"],
        stats["verified"],
        stats["failed"],
    )
    return stats
