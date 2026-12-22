"""
Workflow and integration tests for CRM OCR processing, app_settings, and Celery Beat cron tasks.
"""

from unittest.mock import MagicMock, patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from core.apps.crm import (
    app_settings,
    get_customer_identification_model,
    get_customer_model,
)
from core.apps.crm.constants import IdentityStatusChoices, IdentityTypeChoices
from core.apps.crm.factories import CustomerFactory, CustomerIdentificationFactory
from core.apps.crm.interface_types import CRMInterfaceTypeChoices
from core.apps.crm.tasks import (
    process_identification_record,
    process_unverified_identifications,
)
from core.libraries.swappable_settings.factories import ConfigurationFactory
from core.services import get_ocr_service
from core.services.ocr import OCRResult, OCRService

Customer = get_customer_model()
CustomerIdentification = get_customer_identification_model()


class TestCRMOCRSettings:
    """Verify CRM app_settings DB-backed OCR configuration."""

    def test_crm_app_settings_and_db_config(self):
        """CRM settings expose configurable thresholds and get_ocr_service() returns OCRService."""
        from core.libraries.swappable_settings import (  # noqa: PLC0415
            get_configuration_model,
        )

        ConfigurationModel = get_configuration_model()
        assert isinstance(get_ocr_service(), OCRService)
        assert not hasattr(app_settings, "OCR_SERVICE")
        with (
            patch.object(
                ConfigurationModel,
                "get_configuration",
                side_effect=lambda interface_type: (
                    {
                        "max_document_upload_size": 10 * 1024 * 1024,
                        "ocr_native_text_min_chars": 50,
                    }
                    if interface_type == CRMInterfaceTypeChoices.CRM_CONFIGURATION.value
                    else {
                        "ocr_dpi": 250,
                        "ocr_lang": "eng",
                        "ocr_min_chars": 40,
                        "ocr_mask_pii": True,
                        "ocr_max_document_size": 5 * 1024 * 1024,
                        "ocr_max_page_count": 4,
                    }
                ),
            ),
            patch.object(ConfigurationModel, "validate_configuration"),
        ):
            assert app_settings.MAX_DOCUMENT_UPLOAD_SIZE == 10 * 1024 * 1024
            assert app_settings.OCR_NATIVE_TEXT_MIN_CHARS == 50
            assert app_settings.OCR_DPI == 250
            assert app_settings.OCR_LANG == "eng"
            assert app_settings.OCR_MIN_CHARS == 40
            assert app_settings.OCR_MASK_PII is True
            assert app_settings.OCR_MAX_DOCUMENT_SIZE == 5 * 1024 * 1024
            assert app_settings.OCR_MAX_PAGE_COUNT == 4


@pytest.mark.django_db
class TestOCRTasksAndBeatCron:
    """Test Celery background execution and Beat cron batch processing."""

    @pytest.fixture(autouse=True)
    def setup_crm_configuration(self):
        """Ensure crm_configuration and ocr_configuration exist in the test DB."""
        ConfigurationFactory(
            interface_type=CRMInterfaceTypeChoices.CRM_CONFIGURATION.value,
            details={
                "max_document_upload_size": 10 * 1024 * 1024,
                "ocr_native_text_min_chars": 50,
            },
        )
        ConfigurationFactory(
            interface_type=CRMInterfaceTypeChoices.OCR_CONFIGURATION.value,
            details={
                "ocr_dpi": 200,
                "ocr_lang": "eng+hin",
                "ocr_min_chars": 30,
                "ocr_mask_pii": True,
                "ocr_max_document_size": 8 * 1024 * 1024,
                "ocr_max_page_count": 5,
            },
        )

    def test_process_identification_record_success_forwards_db_ocr_config(self):
        """Verified OCR extraction updates identification status and passes DB OCR settings."""
        customer = CustomerFactory(first_name="Jane", last_name="Doe")
        dummy_pdf = SimpleUploadedFile(
            "aadhaar.pdf", b"%PDF-1.4 mock content", content_type="application/pdf"
        )
        identification = CustomerIdentificationFactory(
            customer=customer,
            type=IdentityTypeChoices.AADHAAR,
            document=dummy_pdf,
            status=IdentityStatusChoices.PENDING.value,
        )
        try:
            mock_result = OCRResult(
                status="ok",
                document_type="aadhaar",
                confidence=0.9,
                data={
                    "aadhaar_number": "XXXXXXXX5678",
                    "name": "Jane Doe",
                    "dob": "1990-08-15",
                },
            )
            fake_process = MagicMock(return_value=mock_result)
            fake_service = MagicMock(
                INPUT_CONTRACT=OCRService.INPUT_CONTRACT,
                process=fake_process,
            )

            with patch(
                "core.apps.crm.tasks.get_ocr_service",
                return_value=fake_service,
            ):
                success = process_identification_record(identification)

            assert success is True
            ocr_input = fake_process.call_args.args[0]
            assert ocr_input.dpi == 200
            assert ocr_input.lang == "eng+hin"
            assert ocr_input.min_chars == 30
            assert ocr_input.mask_pii is True
            assert ocr_input.max_size == 8 * 1024 * 1024
            assert ocr_input.max_pages == 5

            identification.refresh_from_db()
            assert identification.status == IdentityStatusChoices.VERIFIED.value
            assert identification.is_verified is True
            assert identification.verified_on == timezone.now().date()
            assert identification.details["aadhaar_number"] == "XXXXXXXX5678"
            assert identification.details["name"] == "Jane Doe"
        finally:
            if identification.document:
                identification.document.delete(save=False)

    def test_process_identification_record_failure(self):
        """OCR extraction errors persist VERIFICATION_FAILED and error code in details."""
        customer = CustomerFactory(first_name="John", last_name="Doe")
        dummy_pdf = SimpleUploadedFile(
            "doc.pdf", b"%PDF-1.4 empty", content_type="application/pdf"
        )
        identification = CustomerIdentificationFactory(
            customer=customer,
            type=IdentityTypeChoices.AADHAAR,
            document=dummy_pdf,
            status=IdentityStatusChoices.PENDING.value,
        )
        try:
            mock_error = OCRResult(
                status="error",
                document_type="aadhaar",
                error_code="no_text",
                data={},
            )
            fake_service = MagicMock(
                INPUT_CONTRACT=OCRService.INPUT_CONTRACT,
                process=MagicMock(return_value=mock_error),
            )
            with patch(
                "core.apps.crm.tasks.get_ocr_service",
                return_value=fake_service,
            ):
                success = process_identification_record(identification)

            assert success is False
            identification.refresh_from_db()
            assert (
                identification.status == IdentityStatusChoices.VERIFICATION_FAILED.value
            )
            assert identification.is_verified is False
            assert identification.details.get("error") == "no_text"
        finally:
            if identification.document:
                identification.document.delete(save=False)

    def test_process_unverified_identifications_batch(self):
        """Periodic batch task verifies pending CustomerIdentification records via OCRService."""
        customer = CustomerFactory(first_name="Batch", last_name="User")
        dummy_pdf1 = SimpleUploadedFile(
            "doc1.pdf", b"%PDF-1.4 doc1", content_type="application/pdf"
        )
        dummy_pdf2 = SimpleUploadedFile(
            "doc2.pdf", b"%PDF-1.4 doc2", content_type="application/pdf"
        )

        id1 = CustomerIdentificationFactory(
            customer=customer,
            type=IdentityTypeChoices.DRIVING_LICENSE,
            document=dummy_pdf1,
            status=IdentityStatusChoices.PENDING.value,
        )
        id2 = CustomerIdentificationFactory(
            customer=customer,
            type=IdentityTypeChoices.AADHAAR,
            document=dummy_pdf2,
            status=IdentityStatusChoices.PENDING.value,
        )
        try:
            mock_ok = OCRResult(
                status="ok",
                document_type="driving_license",
                confidence=0.85,
                data={"license_number": "DL-1234"},
            )
            fake_service = MagicMock(
                INPUT_CONTRACT=OCRService.INPUT_CONTRACT,
                process=MagicMock(return_value=mock_ok),
            )

            with patch(
                "core.apps.crm.tasks.get_ocr_service",
                return_value=fake_service,
            ):
                stats = process_unverified_identifications(batch_size=10)

            assert stats["total"] >= 2
            assert stats["verified"] >= 2
            id1.refresh_from_db()
            id2.refresh_from_db()
            assert id1.status == IdentityStatusChoices.VERIFIED.value
            assert id2.status == IdentityStatusChoices.VERIFIED.value
        finally:
            for ident in (id1, id2):
                if ident.document:
                    ident.document.delete(save=False)
