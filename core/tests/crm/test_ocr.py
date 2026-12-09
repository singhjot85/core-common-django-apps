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
from core.apps.crm.adapters import CRMOCRServiceLogAdapter
from core.apps.crm.constants import IdentityStatusChoices, IdentityTypeChoices
from core.apps.crm.factories import CustomerFactory, CustomerIdentificationFactory
from core.apps.crm.interface_types import CRMInterfaceTypeChoices
from core.apps.crm.tasks import (
    process_identification_record,
    process_unverified_identifications_cron,
)
from core.libraries.swappable_settings.factories import ConfigurationFactory
from core.services import get_ocr_service
from core.services.ocr import OCRInput, OCRResult, OCRService

Customer = get_customer_model()
CustomerIdentification = get_customer_identification_model()


class TestCRMOCRSettingsAndAdapters:
    """Verify CRM app_settings OCR configuration and concrete log adapter."""

    def test_crm_app_settings_and_db_config(self):
        """CRM settings expose configurable thresholds and get_ocr_service() returns OCRService."""
        from unittest.mock import patch  # noqa: PLC0415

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
                return_value={
                    "max_document_upload_size": 10 * 1024 * 1024,
                    "ocr_native_text_min_chars": 50,
                },
            ),
            patch.object(ConfigurationModel, "validate_configuration"),
        ):
            assert app_settings.max_document_upload_size == 10 * 1024 * 1024
            assert app_settings.ocr_native_text_min_chars == 50
            assert app_settings.MAX_DOCUMENT_UPLOAD_SIZE == 10 * 1024 * 1024
            assert app_settings.OCR_NATIVE_TEXT_MIN_CHARS == 50

    def test_crm_ocr_log_adapter_records_without_error(self, caplog):
        """CRMOCRServiceLogAdapter emits operational info/warning logs cleanly."""
        adapter = CRMOCRServiceLogAdapter()
        req = OCRInput(pdf_bytes=b"%PDF-1.4", doc_type="aadhaar")
        ok_res = OCRResult(status="ok", document_type="aadhaar", confidence=0.8)
        err_res = OCRResult(
            status="error", document_type="aadhaar", error_code="no_text"
        )

        adapter.record(req, ok_res, identification_id="id-1")
        adapter.record(req, err_res, identification_id="id-2")


@pytest.mark.django_db
class TestOCRTasksAndBeatCron:
    """Test Celery background execution and Beat cron batch processing."""

    @pytest.fixture(autouse=True)
    def setup_crm_configuration(self):
        """Ensure crm_configuration exists in the test DB for OCR settings lookup."""
        ConfigurationFactory(
            interface_type=CRMInterfaceTypeChoices.CRM_CONFIGURATION.value,
            details={
                "max_document_upload_size": 10 * 1024 * 1024,
                "ocr_native_text_min_chars": 50,
            },
        )

    def test_process_identification_record_success(self):
        """Verified OCR extraction updates identification status, date, and extracted details."""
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
                    "aadhaar_number": "999912345678",
                    "name": "Jane Doe",
                    "dob": "1990-08-15",
                },
            )

            with patch(
                "core.apps.crm.tasks.get_ocr_service",
                return_value=MagicMock(process=MagicMock(return_value=mock_result)),
            ):
                success = process_identification_record(identification)

            assert success is True
            identification.refresh_from_db()
            assert identification.status == IdentityStatusChoices.VERIFIED.value
            assert identification.is_verified is True
            assert identification.verified_on == timezone.now().date()
            assert identification.details["aadhaar_number"] == "999912345678"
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
            with patch(
                "core.apps.crm.tasks.get_ocr_service",
                return_value=MagicMock(process=MagicMock(return_value=mock_error)),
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

    def test_process_unverified_identifications_cron_batch(self):
        """Batch cron verifies pending CustomerIdentification records via OCR_SERVICE."""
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

            with patch(
                "core.apps.crm.tasks.get_ocr_service",
                return_value=MagicMock(process=MagicMock(return_value=mock_ok)),
            ):
                stats = process_unverified_identifications_cron(batch_size=10)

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
