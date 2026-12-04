"""
Unit tests for shared ``core.services`` base primitives, routing, and getters.
"""

from types import SimpleNamespace

import pytest

from core.services import (
    BaseService,
    BaseServiceLogAdapter,
    get_email_service,
    get_ocr_service,
    get_payment_service,
    get_sms_service,
)
from core.services.email import EmailService, MockEmailService
from core.services.ocr import OCRService
from core.services.payments import MockPaymentService, PaymentService
from core.services.sms import MockSMSService, SMSService


class _SampleBackend:
    def __init__(self, api_key: str = "", timeout: int = 10) -> None:
        self.api_key = api_key
        self.timeout = timeout


class _MockSampleService(BaseService):
    pass


class _LiveSampleService(BaseService):
    SERVICE_KEY = "sample_test_service"  # pragma: allowlist secret
    MOCK_SERVICE_CLASS = _MockSampleService


class TestBaseServicePrimitives:
    """Tests for BaseService, __new__ mock routing, credentials extraction, and getters."""

    def test_base_service_log_adapter_requires_record_implementation(self):
        """Instantiating BaseServiceLogAdapter directly raises TypeError."""
        with pytest.raises(TypeError):
            BaseServiceLogAdapter()

    def test_base_service_defaults_log_adapter_to_none(self):
        """Concrete BaseService subclass allows zero-arg init."""

        class _MinimalService(BaseService):
            pass

        service = _MinimalService()
        assert service.log_adapter is None
        assert service.credentials == {}

    def test_base_service_new_defaults_to_mock_when_integration_missing(self):
        """When Integration lookup fails, __new__ falls back to mock=kwargs.get('mock', True)."""
        assert isinstance(_LiveSampleService(), _MockSampleService)
        assert isinstance(_LiveSampleService(mock=False), _LiveSampleService)

    def test_base_service_extracts_credentials_and_builds_backend(self):
        """Integration.credentials.details populates self.credentials and filters backend kwargs."""
        fake_integration = SimpleNamespace(
            mock=False,
            credentials=SimpleNamespace(
                details={
                    "api_key": "secret-123",  # pragma: allowlist secret
                    "ignored": "extra",
                },
            ),
        )
        service = _LiveSampleService(integration=fake_integration)

        assert isinstance(service, _LiveSampleService)
        assert service.integration is fake_integration
        expected = {
            "api_key": "secret-123",  # pragma: allowlist secret
            "ignored": "extra",
        }
        assert service.credentials == expected

        backend = service.build_backend(_SampleBackend)
        assert isinstance(backend, _SampleBackend)
        assert backend.api_key == "secret-123"  # pragma: allowlist secret
        assert backend.timeout == 10

    def test_central_getters_route_correctly(self):
        """core.services getters instantiate the expected service or mock fallback."""
        assert isinstance(get_ocr_service(), OCRService)
        assert isinstance(get_email_service(), MockEmailService)
        assert isinstance(get_email_service(mock=False), EmailService)
        assert isinstance(get_sms_service(), MockSMSService)
        assert isinstance(get_sms_service(mock=False), SMSService)
        assert isinstance(get_payment_service(), MockPaymentService)
        assert isinstance(get_payment_service(mock=False), PaymentService)

    def test_services_expose_contracts_and_default_log_adapters(self):
        """Every service binds INPUT_CONTRACT, OUTPUT_CONTRACT, and default LOG_ADAPTER."""
        for getter in (
            get_ocr_service,
            get_email_service,
            get_sms_service,
            get_payment_service,
        ):
            service = getter()
            assert service.INPUT_CONTRACT is not None
            assert service.OUTPUT_CONTRACT is not None
            assert service.LOG_ADAPTER is not None
            assert isinstance(service.log_adapter, service.LOG_ADAPTER)
