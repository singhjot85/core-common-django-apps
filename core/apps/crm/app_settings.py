"""
App settings and runtime configuration for CRM application.
"""

from core.apps.crm.interface_types import CRMInterfaceTypeChoices
from core.libraries.swappable_settings import BaseSettings, Configuration


class CRMSettings(BaseSettings):
    """
    App settings and runtime configuration for CRM application.
    """

    SETTINGS_KEY = "CORE_CRM_SETTINGS"

    MAX_DOCUMENT_UPLOAD_SIZE = Configuration(
        default=10 * 1024 * 1024,  # 10 MB
        interface_type=CRMInterfaceTypeChoices.CRM_CONFIGURATION.value,
        data_type=int,
        help_text="Maximum allowed file size in bytes for uploaded KYC identification documents.",
    )
    OCR_NATIVE_TEXT_MIN_CHARS = Configuration(
        default=50,
        interface_type=CRMInterfaceTypeChoices.CRM_CONFIGURATION.value,
        data_type=int,
        help_text="Minimum character count in native PDF text layer to prefer digital text over OCR.",
    )
    OCR_DPI = Configuration(
        default=300,
        interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
        data_type=int,
        help_text="Rendering resolution (DPI) passed to Tesseract OCR for rasterized PDF pages.",
    )
    OCR_LANG = Configuration(
        default="eng+hin",
        interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
        data_type=str,
        help_text="Tesseract language codes separated by '+'.",
    )
    OCR_MIN_CHARS = Configuration(
        default=50,
        interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
        data_type=int,
        help_text="Minimum character count in native PDF text layer to skip OCR.",
    )
    OCR_MASK_PII = Configuration(
        default=False,
        interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
        data_type=bool,
        help_text="Mask sensitive identifier values in parsed OCR results.",
    )
    OCR_MAX_DOCUMENT_SIZE = Configuration(
        default=10 * 1024 * 1024,  # 10 MB
        interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
        data_type=int,
        help_text="Maximum allowed PDF byte size accepted by OCR validation.",
    )
    OCR_MAX_PAGE_COUNT = Configuration(
        default=10,
        interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
        data_type=int,
        help_text="Maximum allowed PDF page count accepted by OCR validation.",
    )
