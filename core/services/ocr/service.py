"""
Document OCR service orchestrating validation, text extraction, and parsing.
"""

import dataclasses
import logging
import uuid

from core.services.base import BaseService
from core.services.logging import queue_service_log
from core.services.ocr.classifier import classify
from core.services.ocr.contracts import OCRInput, OCRResult
from core.services.ocr.engine import extract_text
from core.services.ocr.parsers import PARSER_REGISTRY
from core.services.ocr.sanitizer import clean_text, sanitize_result
from core.services.ocr.validators import validate_pdf

LOGGER = logging.getLogger(__name__)


class OCRService(BaseService):
    """
    Extract structured fields from Indian KYC and vehicle regulatory PDF documents.

    Validates input PDF binaries using caller-supplied limits, extracts raw text
    via PyMuPDF or Tesseract OCR, classifies document type, parses structured
    metadata, and queues redacted status-only service logs.
    """

    service_label = "CoreOCRService"
    INPUT_CONTRACT = OCRInput
    OUTPUT_CONTRACT = OCRResult

    def process(
        self,
        input_data: OCRInput,
        *,
        log_key: str | None = None,
        identification_id: str | None = None,
    ) -> OCRResult:
        """
        Run the Document OCR pipeline on a validated ``OCRInput`` contract.

        Side effects:
        - Queues a redacted status-only service log when ``log_key`` is supplied.

        Args:
            input_data (OCRInput): Structured OCR parameters including PDF bytes
                and database-backed engine/validation configuration.
            log_key (str, optional): Registered destination log model key.
            identification_id (str, optional): Caller record ID for log tracing.

        Returns:
            OCRResult: Sanitized extraction result dataclass.

        Raises:
            RuntimeError: ``input_data`` is not an ``OCRInput`` instance.
            InvalidDocumentError: When the input PDF fails validation.
            OCRExtractionError: When text extraction fails unrecoverably.
            ImproperlyConfigured: The supplied ``log_key`` is not registered.
        """
        if not isinstance(input_data, OCRInput):
            raise RuntimeError("Invalid service contract")

        reference_id = input_data.reference_id or str(uuid.uuid4())
        input_data.reference_id = reference_id

        validate_pdf(
            input_data.pdf_bytes,
            max_size=input_data.max_size,
            max_pages=input_data.max_pages,
        )
        raw_text = clean_text(
            extract_text(
                input_data.pdf_bytes,
                dpi=input_data.dpi,
                lang=input_data.lang,
                min_chars=input_data.min_chars,
            )
        )

        if not raw_text:
            result = sanitize_result(
                {
                    "status": "error",
                    "error_code": "no_text",
                    "document_type": input_data.doc_type or "unknown",
                }
            )
            result.reference_id = reference_id
            self._queue_result(input_data, result, log_key, identification_id)
            return result

        document_type = input_data.doc_type or classify(raw_text)
        parser_cls = PARSER_REGISTRY.get(document_type)
        if not parser_cls:
            result = sanitize_result(
                {
                    "status": "error",
                    "error_code": "unknown_document_type",
                    "document_type": document_type,
                }
            )
            result.reference_id = reference_id
            self._queue_result(input_data, result, log_key, identification_id)
            return result

        parser = parser_cls()
        parsed_data = parser.parse(raw_text, mask=input_data.mask_pii)
        filled_fields = sum(
            val not in (None, "", [], False) for val in parsed_data.values()
        )
        confidence = round(filled_fields / len(parsed_data), 2) if parsed_data else 0.0

        result = sanitize_result(
            {
                "status": "ok",
                "document_type": document_type,
                "confidence": confidence,
                "data": parsed_data,
            }
        )
        result.reference_id = reference_id
        self._queue_result(input_data, result, log_key, identification_id)
        return result

    def _queue_result(
        self,
        input_data: OCRInput,
        result: OCRResult,
        log_key: str | None,
        identification_id: str | None,
    ) -> None:
        """
        Queue OCR status metadata only, never document bytes or extracted PII.
        """
        queue_service_log(
            service=self.service_label,
            log_key=log_key,
            input_data=input_data,
            output=dataclasses.replace(result, data={}),
            idempotency_key=result.reference_id,
            identification_id=identification_id,
        )
