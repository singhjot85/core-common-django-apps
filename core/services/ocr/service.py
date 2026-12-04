"""
Document OCR service orchestrating validation, text extraction, parsing, and log hooks.
"""

import logging
from typing import Any

from core.services.base import BaseService
from core.services.ocr.adapters import (
    LoggingOCRServiceLogAdapter,
    OCRServiceLogAdapter,
)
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

    Validates input PDF binaries, extracts raw text via PyMuPDF or Tesseract OCR,
    classifies document type, parses structured metadata, and records outcomes
    through ``LOG_ADAPTER``.
    """

    SERVICE_KEY = "ocr"  # pragma: allowlist secret
    INPUT_CONTRACT = OCRInput
    OUTPUT_CONTRACT = OCRResult
    LOG_ADAPTER = LoggingOCRServiceLogAdapter

    def __init__(
        self,
        log_adapter: OCRServiceLogAdapter | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the OCR service.

        Args:
            log_adapter (OCRServiceLogAdapter, optional): Default log adapter invoked
                after processing. Defaults to ``LOG_ADAPTER``.
            **kwargs (Any): Optional ``BaseService`` context arguments.
        """
        super().__init__(log_adapter=log_adapter, **kwargs)

    def process(
        self,
        input_data: OCRInput,
        log_adapter: OCRServiceLogAdapter | None = None,
        **adapter_kwargs: Any,
    ) -> OCRResult:
        """
        Run the Document OCR pipeline on a structured ``OCRInput`` contract.

        Side effects:
        - Invokes ``log_adapter.record(input_data, result, **adapter_kwargs)``
          with the finalized ``OCRResult``.

        Args:
            input_data (OCRInput): Structured OCR parameters including PDF bytes.
            log_adapter (OCRServiceLogAdapter, optional): Per-call adapter override.
                Defaults to ``self.log_adapter``.
            **adapter_kwargs (Any): Extra context forwarded to the log adapter.

        Returns:
            OCRResult: Sanitized extraction result dataclass.

        Raises:
            InvalidDocumentError: When the input PDF fails validation.
            OCRExtractionError: When text extraction fails unrecoverably.
        """
        validate_pdf(input_data.pdf_bytes)
        raw_text = clean_text(
            extract_text(
                input_data.pdf_bytes,
                dpi=input_data.dpi,
                lang=input_data.lang,
                min_chars=input_data.min_chars,
            )
        )
        adapter = log_adapter or self.log_adapter

        if not raw_text:
            result = sanitize_result(
                {
                    "status": "error",
                    "error_code": "no_text",
                    "document_type": input_data.doc_type or "unknown",
                }
            )
            # adapter.record(input_data, result, **adapter_kwargs)
            adapter.record_ocr_failure(input_data, result, **adapter_kwargs)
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
            adapter.record_ocr_failure(input_data, result, **adapter_kwargs)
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
        # adapter.record(input_data, result, **adapter_kwargs)
        adapter.record_ocr_success(input_data, result, **adapter_kwargs)
        return result
