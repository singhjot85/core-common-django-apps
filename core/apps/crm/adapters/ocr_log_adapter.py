"""
Concrete service log adapters for the CRM app.
"""

import logging
from typing import Any

from core.services.ocr import OCRInput, OCRResult, OCRServiceLogAdapter

LOGGER = logging.getLogger(__name__)


class CRMOCRServiceLogAdapter(OCRServiceLogAdapter):
    """
    CRM audit log adapter for Document OCR processing runs.

    Emits structured operational logs without leaking extracted PII.
    """

    def _record(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> None:
        """
        Log OCR outcome summary for a CRM identification record.

        Args:
            input_data (OCRInput): OCR processing request parameters.
            output_data (OCRResult): Standardized OCR outcome dataclass.
            **kwargs (Any): Optional ``identification_id`` context.
        """
        identification_id = kwargs.get("identification_id")
        if output_data.status == "ok":
            LOGGER.info(
                "OCR processed identification=%s type=%s confidence=%s",
                identification_id,
                output_data.document_type,
                output_data.confidence,
            )
        else:
            LOGGER.warning(
                "OCR failed identification=%s type=%s error_code=%s",
                identification_id,
                output_data.document_type,
                output_data.error_code,
            )
