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

    @property
    def max_document_upload_size(self) -> int:
        """
        Return maximum document upload size in bytes from Configuration.
        """
        return int(self.MAX_DOCUMENT_UPLOAD_SIZE)

    @property
    def ocr_native_text_min_chars(self) -> int:
        """
        Return minimum native PDF text character threshold from Configuration.
        """
        return int(self.OCR_NATIVE_TEXT_MIN_CHARS)
