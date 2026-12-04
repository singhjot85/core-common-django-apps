"""
Document OCR Service for Indian KYC and Vehicle Regulatory Documents.

Supports validation, classification, and structured extraction for:
- Aadhaar Card (`aadhaar`)
- Driving License (`driving_license`)
- Registration Certificate (`registration_certificate`)
- Pollution Under Control Certificate (`puc`)
- Vehicle Insurance (`insurance`)
"""

from .adapters import LoggingOCRServiceLogAdapter, OCRServiceLogAdapter
from .classifier import classify
from .contracts import (
    AadhaarData,
    DocumentData,
    DrivingLicenseData,
    InsuranceData,
    OCRInput,
    OCRResult,
    PUCCertificateData,
    RegistrationCertificateData,
)
from .engine import extract_text
from .exceptions import InvalidDocumentError, OCRExtractionError
from .parsers import PARSER_REGISTRY
from .sanitizer import clean_text, mask_tail, sanitize_result
from .service import OCRService
from .validators import numeric_value, validate_pdf


def get_ocr_service(*args, **kwargs) -> OCRService:
    """
    Resolve and return an ``OCRService`` instance for the current tenant context.

    Args:
        *args: Positional arguments forwarded to ``OCRService``.
        **kwargs: Keyword arguments forwarded to ``OCRService``.

    Returns:
        OCRService: Configured OCR service instance.
    """
    return OCRService(*args, **kwargs)


def process_document(
    pdf_bytes: bytes,
    doc_type: str | None = None,
    mask_pii: bool = False,
    min_chars: int = 50,
) -> OCRResult:
    """
    Process an uploaded document PDF via ``get_ocr_service()``.

    Args:
        pdf_bytes (bytes): Binary PDF content.
        doc_type (str, optional): Target document type if known. Defaults to None.
        mask_pii (bool, optional): Mask sensitive identifier numbers. Defaults to False.
        min_chars (int, optional): Minimum native text characters before OCR fallback.
            Defaults to 50.

    Returns:
        OCRResult: Standardized extraction output dataclass.
    """
    service = get_ocr_service()
    return service.process(
        service.INPUT_CONTRACT(
            pdf_bytes=pdf_bytes,
            doc_type=doc_type,
            mask_pii=mask_pii,
            min_chars=min_chars,
        )
    )


__all__ = [
    "AadhaarData",
    "DocumentData",
    "DrivingLicenseData",
    "InsuranceData",
    "InvalidDocumentError",
    "LoggingOCRServiceLogAdapter",
    "OCRExtractionError",
    "OCRInput",
    "OCRResult",
    "OCRService",
    "OCRServiceLogAdapter",
    "PARSER_REGISTRY",
    "PUCCertificateData",
    "RegistrationCertificateData",
    "classify",
    "clean_text",
    "extract_text",
    "get_ocr_service",
    "mask_tail",
    "numeric_value",
    "process_document",
    "sanitize_result",
    "validate_pdf",
]
