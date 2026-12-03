"""
Log adapter templates for Document OCR processing.
"""

import abc
from typing import Any

from core.services.base import BaseServiceLogAdapter
from core.services.ocr.contracts import OCRInput, OCRResult


class OCRServiceLogAdapter(BaseServiceLogAdapter):
    """
    Abstract log adapter template for Document OCR runs.

    Domain apps implement concrete subclasses to audit OCR outcomes against
    their own storage/logging models without coupling OCR logic to ``core.apps.*``.
    """

    @abc.abstractmethod
    def record(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> Any:
        """
        Persist or emit an audit record for an OCR processing execution.

        Args:
            input_data (OCRInput): Structured OCR request parameters.
            output_data (OCRResult): Standardized OCR outcome dataclass.
            **kwargs (Any): Optional caller context (e.g. ``identification_id``).

        Returns:
            Any: Optional log identifier or adapter result.
        """
        raise NotImplementedError


class NoOpOCRServiceLogAdapter(OCRServiceLogAdapter):
    """
    Default no-op OCR log adapter when no audit persistence is required.
    """

    def record(
        self,
        input_data: OCRInput,
        output_data: OCRResult,
        **kwargs: Any,
    ) -> None:
        """
        Accept OCR execution outcome without side effects.
        """
        return None
