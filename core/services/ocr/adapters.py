"""
Log adapter templates for Document OCR processing.
"""

import abc
import logging
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.ocr.contracts import OCRInput, OCRResult

LOGGER = logging.getLogger(__name__)


class OCRServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for Document OCR runs.

    Provides ``record_ocr_success`` and ``record_ocr_failure`` event hooks that
    standardize outcome logging before delegating to ``_record``.
    """

    def record(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> Any:
        """
        Route OCR execution outcome to ``record_ocr_success`` or ``record_ocr_failure``.
        """
        if output_data.status == "ok":
            return self.record_ocr_success(input_data, output_data, **kwargs)
        return self.record_ocr_failure(input_data, output_data, **kwargs)

    def record_ocr_success(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> Any:
        """
        Record a successful OCR extraction outcome.
        """
        output_data.status = "ok"
        return self._record(input_data, output_data, **kwargs)

    def record_ocr_failure(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> Any:
        """
        Record a failed OCR extraction outcome.
        """
        output_data.status = "error"
        return self._record(input_data, output_data, **kwargs)

    @abc.abstractmethod
    def _record(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> Any:
        """
        Persist or emit the finalized OCR execution log event.
        """
        raise NotImplementedError


class LoggingOCRServiceLogAdapter(OCRServiceLogAdapter):
    """
    Default OCR log adapter emitting structured operational logs.
    """

    def _record(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> None:
        if output_data.status == "ok":
            LOGGER.info(
                "[OCRService] Extracted document type=%s confidence=%s",
                output_data.document_type,
                output_data.confidence,
            )
        else:
            LOGGER.warning(
                "[OCRService] Failed extraction type=%s error_code=%s",
                output_data.document_type,
                output_data.error_code,
            )
