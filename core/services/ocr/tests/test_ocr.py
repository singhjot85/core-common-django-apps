"""
Unit and contract tests for ``core.services.ocr``.
"""

import re
from unittest.mock import patch

import pytest

from core.services.ocr import (
    InvalidDocumentError,
    OCRInput,
    OCRResult,
    OCRService,
    OCRServiceLogAdapter,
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


class _RecordingOCRLogAdapter(OCRServiceLogAdapter):
    """In-memory test adapter capturing OCR audit events."""

    def __init__(self) -> None:
        self.events: list[tuple[OCRInput, OCRResult, dict]] = []

    def _record(self, input_data: OCRInput, output_data: OCRResult, **kwargs) -> None:
        self.events.append((input_data, output_data, kwargs))


class TestOCRValidatorsAndSanitizers:
    """Test pure helper functions in validators and sanitizers."""

    def test_verhoeff_ok(self):
        """Valid Verhoeff checksum passes and tampered digit fails."""
        assert verhoeff_ok("999912345678") is True
        assert verhoeff_ok("999912345679") is False

    def test_norm_date(self):
        """Various Indian and ISO date formats normalize to YYYY-MM-DD."""
        assert norm_date("15/08/1990") == "1990-08-15"
        assert norm_date("15-08-1990") == "1990-08-15"
        assert norm_date("1990-08-15") == "1990-08-15"
        assert norm_date("invalid-date") is None
        assert norm_date(None) is None

    def test_find_dates(self):
        """Extract all valid normalized dates from text."""
        text = "Issued on 10/01/2020 and valid until 09/01/2030."
        dates = find_dates(text)
        assert dates == ["2020-01-10", "2030-01-09"]

    def test_find_vehicle_no(self):
        """Standard and BH-series registration plates normalize cleanly."""
        assert find_vehicle_no("Vehicle: DL-01-AB-1234") == "DL01AB1234"
        assert find_vehicle_no("BH series: 22 BH 1234 AA") == "22BH1234AA"
        assert find_vehicle_no("No plate here") is None

    def test_numeric_value(self):
        """Numeric matcher strips commas and converts to float."""
        match = re.search(r"([\d,]+(?:\.\d+)?)", "IDV: 1,25,000.50")
        assert numeric_value(match) == 125000.50
        assert numeric_value(None) is None

    def test_mask_tail(self):
        """Masking preserves trailing digits while hiding prefix."""
        assert mask_tail("123456789012", 4) == "XXXXXXXX9012"
        assert mask_tail("1234", 4) == "1234"
        assert mask_tail(None) is None

    def test_clean_name_and_text(self):
        """Name and whitespace cleaners normalize noisy OCR fragments."""
        assert clean_name("Name: Jane Doe 123") == "Jane Doe"
        assert clean_name("Father's Name: John Doe") == "John Doe"
        assert clean_name("A") is None
        assert clean_text("  hello   world \n test  ") == "hello world test"

    def test_after_label(self):
        """Extract values trailing matched labels."""
        text = "Name: Jane Doe\nAddress: Sector 17, Chandigarh"
        assert after_label(text, [r"Name"]) == "Jane Doe"
        assert after_label(text, [r"Address"]) == "Sector 17, Chandigarh"
        assert after_label(text, [r"Missing"]) is None

    def test_validate_pdf_rejects_non_pdf(self):
        """Non-PDF headers raise InvalidDocumentError."""
        with pytest.raises(InvalidDocumentError, match="not a valid PDF"):
            validate_pdf(b"plain text file")

    def test_validate_pdf_rejects_oversized_file(self):
        """Files exceeding max_size raise InvalidDocumentError."""
        large_bytes = b"%PDF-" + b"0" * 15
        with pytest.raises(InvalidDocumentError, match="exceeds maximum"):
            validate_pdf(large_bytes, max_size=10)


class TestOCRClassifiersAndParsers:
    """Test heuristic classification and document-specific parsing."""

    def test_classify_detects_document_types(self):
        """Keyword scoring detects Aadhaar, DL, PUC, Insurance, RC, and unknown."""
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
        """AadhaarParser extracts and optionally masks Aadhaar digits."""
        text = """
        GOVERNMENT OF INDIA
        Jane Doe
        DOB: 15/08/1990
        FEMALE
        9999 1234 5678
        """
        parser = AadhaarParser()
        raw_data = parser.parse(text)
        assert raw_data["aadhaar_number"] == "999912345678"
        assert raw_data["name"] == "Jane Doe"
        assert raw_data["dob"] == "1990-08-15"
        assert raw_data["gender"] == "FEMALE"

        masked_data = parser.parse(text, mask=True)
        assert masked_data["aadhaar_number"] == "XXXXXXXX5678"

    def test_license_parser(self):
        """DrivingLicenseParser extracts number, holder, DOB, blood group, and classes."""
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
        parser = DrivingLicenseParser()
        raw_data = parser.parse(text)
        assert raw_data["license_number"] == "DL04 20110012345"
        assert raw_data["name"] == "Jane Doe"
        assert raw_data["guardian_name"] == "John Doe"
        assert raw_data["dob"] == "1990-08-15"
        assert raw_data["blood_group"] == "O+"
        assert "LMV" in raw_data["vehicle_classes"]
        assert raw_data["pin_code"] == "160017"

        masked_data = parser.parse(text, mask=True)
        assert masked_data["license_number"] == "XXXXXXXXXXXX2345"

    def test_puc_parser(self):
        """PUCCertificateParser extracts vehicle number, test dates, and emission metrics."""
        text = """
        POLLUTION UNDER CONTROL CERTIFICATE
        Vehicle No: DL 01 AB 1234
        Certificate No: PUC123456
        Test Date: 10/01/2023
        Valid Upto: 09/01/2024
        Fuel: PETROL
        CO: 0.15
        HC: 120
        PASS
        """
        parser = PUCCertificateParser()
        data = parser.parse(text, mask=True)
        assert data["vehicle_number"] == "DL01AB1234"
        assert data["certificate_number"] == "PUC123456"
        assert data["test_date"] == "2023-01-10"
        assert data["valid_upto"] == "2024-01-09"
        assert data["fuel_type"] == "PETROL"
        assert data["result"] == "PASS"

    def test_insurance_parser(self):
        """InsuranceParser extracts policy metadata, validity dates, IDV, and premium."""
        text = """
        CERTIFICATE OF INSURANCE
        ABC GENERAL INSURANCE COMPANY LIMITED
        Policy No: POL-987654321
        Insured Name: Jane Doe
        Vehicle No: DL 01 AB 1234
        Chassis No: MA3ER65S001234567
        Engine No: K12MN1234567
        Starts: 01/01/2023
        Expires: 31/12/2023
        IDV: 500,000
        Total Premium: 15,250
        """
        parser = InsuranceParser()
        data = parser.parse(text, mask=True)
        assert data["policy_number"] == "POL-987654321"
        assert data["insured_name"] == "Jane Doe"
        assert data["vehicle_number"] == "DL01AB1234"
        assert data["valid_from"] == "2023-01-01"
        assert data["valid_to"] == "2023-12-31"
        assert data["idv"] == 500000.0
        assert data["total_premium"] == 15250.0

    def test_rc_parser(self):
        """RegistrationCertificateParser extracts RC registration and engine metadata."""
        text = """
        CERTIFICATE OF REGISTRATION
        Registration No: DL 01 AB 1234
        Owner Name: Jane Doe
        Date of Registration: 15/05/2021
        Valid Upto: 14/05/2036
        Vehicle Class: MOTOR CAR
        Maker: MARUTI SUZUKI
        Model: SWIFT
        Fuel: PETROL
        Chassis No: MA3ER65S001234567
        Engine No: K12MN1234567
        """
        parser = RegistrationCertificateParser()
        data = parser.parse(text, mask=True)
        assert data["registration_number"] == "DL01AB1234"
        assert data["owner_name"] == "Jane Doe"
        assert data["date_of_registration"] == "2021-05-15"
        assert data["registration_valid_upto"] == "2036-05-14"
        assert data["fuel_type"] == "PETROL"


class TestOCRServiceContractsAndAdapters:
    """Test OCRService dataclass pipeline and log adapter dispatch."""

    @patch("core.services.ocr.service.validate_pdf")
    @patch(
        "core.services.ocr.service.extract_text",
        return_value="GOVERNMENT OF INDIA\nJane Doe\nDOB: 15/08/1990\nFEMALE\n9999 1234 5678",
    )
    def test_ocr_service_process_returns_ocr_result_and_invokes_adapter(
        self, mock_extract, mock_validate
    ):
        """OCRService returns OCRResult dataclass and records execution via adapter."""
        adapter = _RecordingOCRLogAdapter()
        service = OCRService(log_adapter=adapter)
        req = OCRInput(pdf_bytes=b"%PDF-1.4 fake", doc_type="aadhaar", min_chars=30)

        result = service.process(req, identification_id="rec-1")

        assert isinstance(result, OCRResult)
        assert result.status == "ok"
        assert result.document_type == "aadhaar"
        assert result.data["aadhaar_number"] == "999912345678"
        mock_extract.assert_called_once_with(
            b"%PDF-1.4 fake", dpi=300, lang="eng+hin", min_chars=30
        )
        assert len(adapter.events) == 1
        assert adapter.events[0][1] is result
        assert adapter.events[0][2] == {"identification_id": "rec-1"}

    @patch("core.services.ocr.service.validate_pdf")
    @patch("core.services.ocr.service.extract_text", return_value="")
    def test_ocr_service_no_text_returns_error_result(
        self, mock_extract, mock_validate
    ):
        """Empty extracted text returns structured no_text OCRResult and notifies adapter."""
        adapter = _RecordingOCRLogAdapter()
        service = OCRService(log_adapter=adapter)

        result = service.process(OCRInput(pdf_bytes=b"%PDF-1.4 empty", doc_type="puc"))

        assert result.status == "error"
        assert result.error_code == "no_text"
        assert result.document_type == "puc"
        assert len(adapter.events) == 1

    @patch("core.services.ocr.service.validate_pdf")
    @patch(
        "core.services.ocr.service.extract_text",
        return_value="Random unrelated text document",
    )
    def test_ocr_service_unknown_doc_type_returns_error_result(
        self, mock_extract, mock_validate
    ):
        """Unrecognized document text returns unknown_document_type OCRResult."""
        result = process_document(b"%PDF-1.4 random")

        assert result.status == "error"
        assert result.error_code == "unknown_document_type"
