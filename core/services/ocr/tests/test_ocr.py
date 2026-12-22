"""Unit and contract tests for ``core.services.ocr``."""

import re
from unittest.mock import patch

import pytest

from core.services.ocr import (
    InvalidDocumentError,
    OCRInput,
    OCRResult,
    OCRService,
    classify,
    numeric_value,
    process_document,
    validate_pdf,
)
from core.services.ocr.parsers.aadhaar import AadhaarParser
from core.services.ocr.parsers.insurance import InsuranceParser
from core.services.ocr.parsers.license import DrivingLicenseParser
from core.services.ocr.parsers.puc import PUCCertificateParser
from core.services.ocr.parsers.rc import RegistrationCertificateParser
from core.services.ocr.sanitizer import after_label, clean_name, clean_text, mask_tail
from core.services.ocr.validators import (
    find_dates,
    find_vehicle_no,
    norm_date,
    verhoeff_ok,
)


class TestOCRValidatorsAndSanitizers:
    """Test pure helper functions in validators and sanitizers."""

    def test_verhoeff_ok(self):
        assert verhoeff_ok("999912345678") is True
        assert verhoeff_ok("999912345679") is False

    def test_norm_date(self):
        assert norm_date("15/08/1990") == "1990-08-15"
        assert norm_date("15-08-1990") == "1990-08-15"
        assert norm_date("1990-08-15") == "1990-08-15"
        assert norm_date("invalid-date") is None
        assert norm_date(None) is None

    def test_find_dates_and_vehicle_no(self):
        assert find_dates("Issued on 10/01/2020 and valid until 09/01/2030.") == [
            "2020-01-10",
            "2030-01-09",
        ]
        assert find_vehicle_no("Vehicle: DL-01-AB-1234") == "DL01AB1234"
        assert find_vehicle_no("BH series: 22 BH 1234 AA") == "22BH1234AA"
        assert find_vehicle_no("No plate here") is None

    def test_numeric_value_and_mask_tail(self):
        match = re.search(r"([\d,]+(?:\.\d+)?)", "IDV: 1,25,000.50")
        assert numeric_value(match) == 125000.50
        assert numeric_value(None) is None
        assert mask_tail("123456789012", 4) == "XXXXXXXX9012"
        assert mask_tail("1234", 4) == "1234"
        assert mask_tail(None) is None

    def test_clean_name_text_and_after_label(self):
        assert clean_name("Name: Jane Doe 123") == "Jane Doe"
        assert clean_name("Father's Name: John Doe") == "John Doe"
        assert clean_name("A") is None
        assert clean_text("  hello   world \n test  ") == "hello world test"
        text = "Name: Jane Doe\nAddress: Sector 17, Chandigarh"
        assert after_label(text, [r"Name"]) == "Jane Doe"
        assert after_label(text, [r"Missing"]) is None

    def test_validate_pdf_rejects_non_pdf_and_oversized(self):
        with pytest.raises(InvalidDocumentError, match="not a valid PDF"):
            validate_pdf(b"plain text file")
        with pytest.raises(InvalidDocumentError, match="exceeds maximum"):
            validate_pdf(b"%PDF-" + b"0" * 15, max_size=10)


class TestOCRClassifiersAndParsers:
    """Test heuristic classification and document-specific parsing."""

    def test_classify_detects_document_types(self):
        assert (
            classify(
                "Government of India Unique Identification Authority of India Aadhaar"
            )
            == "aadhaar"
        )
        assert classify("Union of India Driving Licence DL NO") == "driving_license"
        assert (
            classify("Pollution Under Control Certificate PUCC Emission Test") == "puc"
        )
        assert (
            classify("Certificate of Insurance Motor Insurance Policy Schedule")
            == "insurance"
        )
        assert (
            classify("Certificate of Registration Form 23 Chassis No")
            == "registration_certificate"
        )
        assert classify("Completely unrelated invoice content") == "unknown"

    def test_aadhaar_parser(self):
        text = """
        GOVERNMENT OF INDIA
        Jane Doe
        DOB: 15/08/1990
        FEMALE
        9999 1234 5678
        """
        raw_data = AadhaarParser().parse(text)
        assert raw_data["aadhaar_number"] == "999912345678"
        assert raw_data["name"] == "Jane Doe"
        assert (
            AadhaarParser().parse(text, mask=True)["aadhaar_number"] == "XXXXXXXX5678"
        )

    def test_license_parser(self):
        text = """
        UNION OF INDIA DRIVING LICENCE
        DL-0420110012345
        Name: Jane Doe
        S/D/W of: John Doe
        DOB: 15/08/1990
        Blood Group: O+
        LMV, MCWG
        Address: Sector 17, Chandigarh
        PIN: 160017
        """
        raw_data = DrivingLicenseParser().parse(text)
        assert raw_data["license_number"] == "DL04 20110012345"
        assert raw_data["name"] == "Jane Doe"
        assert (
            DrivingLicenseParser().parse(text, mask=True)["license_number"]
            == "XXXXXXXXXXXX2345"
        )

    def test_puc_insurance_and_rc_parsers(self):
        puc = PUCCertificateParser().parse(
            "POLLUTION UNDER CONTROL CERTIFICATE\nVehicle No: DL 01 AB 1234\n"
            "Certificate No: PUC123456\nTest Date: 10/01/2023\nValid Upto: 09/01/2024\n"
            "Fuel: PETROL\nPASS",
            mask=True,
        )
        assert puc["vehicle_number"] == "DL01AB1234"
        assert puc["result"] == "PASS"

        ins = InsuranceParser().parse(
            "CERTIFICATE OF INSURANCE\nPolicy No: POL-987654321\nInsured Name: Jane Doe\n"
            "Vehicle No: DL 01 AB 1234\nStarts: 01/01/2023\nExpires: 31/12/2023\n"
            "IDV: 500,000\nTotal Premium: 15,250",
            mask=True,
        )
        assert ins["policy_number"] == "POL-987654321"
        assert ins["total_premium"] == 15250.0

        rc = RegistrationCertificateParser().parse(
            "CERTIFICATE OF REGISTRATION\nRegistration No: DL 01 AB 1234\n"
            "Owner Name: Jane Doe\nDate of Registration: 15/05/2021\n"
            "Valid Upto: 14/05/2036\nFuel: PETROL",
            mask=True,
        )
        assert rc["registration_number"] == "DL01AB1234"


class TestOCRServiceContractsAndRedaction:
    """Test OCRService dataclass pipeline, normalization, and redacted log queuing."""

    def test_ocr_input_contract_cleans_and_redacts_pdf_bytes(self):
        """OCRInput normalizes doc_type/lang and serializes pdf_bytes as None."""
        req = OCRInput(
            pdf_bytes=b"%PDF-1.4 secret", doc_type="  AADHAAR ", lang=" eng "
        )
        assert req.doc_type == "aadhaar"
        assert req.lang == "eng"
        assert req.to_dict()["pdf_bytes"] is None

    @patch("core.services.ocr.service.queue_service_log")
    @patch("core.services.ocr.service.validate_pdf")
    @patch(
        "core.services.ocr.service.extract_text",
        return_value="GOVERNMENT OF INDIA\nJane Doe\nDOB: 15/08/1990\nFEMALE\n9999 1234 5678",
    )
    def test_ocr_service_process_queues_redacted_output(
        self, mock_extract, mock_validate, mock_queue_log
    ):
        """OCRService returns extracted data but strips data dict before queuing log."""
        service = OCRService()
        req = OCRInput(
            pdf_bytes=b"%PDF-1.4 fake",
            doc_type="aadhaar",
            min_chars=30,
            max_size=1234,
            max_pages=2,
        )

        result = service.process(req, log_key="crm.ocr", identification_id="rec-1")

        assert isinstance(result, OCRResult)
        assert result.status == "ok"
        assert result.data["aadhaar_number"] == "999912345678"
        mock_validate.assert_called_once_with(
            b"%PDF-1.4 fake", max_size=1234, max_pages=2
        )
        mock_extract.assert_called_once_with(
            b"%PDF-1.4 fake", dpi=300, lang="eng+hin", min_chars=30
        )
        queued = mock_queue_log.call_args.kwargs
        assert queued["output"].data == {}
        assert queued["input_data"].to_dict()["pdf_bytes"] is None
        assert queued["identification_id"] == "rec-1"

    @patch("core.services.ocr.service.validate_pdf")
    @patch("core.services.ocr.service.extract_text", return_value="")
    def test_ocr_service_no_text_returns_error_result(
        self, mock_extract, mock_validate
    ):
        result = OCRService().process(
            OCRInput(pdf_bytes=b"%PDF-1.4 empty", doc_type="puc")
        )
        assert result.status == "error"
        assert result.error_code == "no_text"
        assert result.document_type == "puc"

    @patch("core.services.ocr.service.validate_pdf")
    @patch(
        "core.services.ocr.service.extract_text",
        return_value="Random unrelated text document",
    )
    def test_ocr_service_unknown_doc_type_returns_error_result(
        self, mock_extract, mock_validate
    ):
        result = process_document(b"%PDF-1.4 random")
        assert result.status == "error"
        assert result.error_code == "unknown_document_type"

    def test_ocr_service_invalid_contract_raises(self):
        with pytest.raises(RuntimeError, match="Invalid service contract"):
            OCRService().process({})
