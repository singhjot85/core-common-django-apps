import pytest

from core.apps.integrations.constants import IntegrationKeyChoices
from core.apps.integrations.factories import IntegrationFactory
from core.apps.integrations.sms import get_sms_log_model
from core.apps.integrations.sms.constants import (
    SMSLogStatusChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.apps.integrations.sms.factories import SMSTemplateFactory
from core.apps.integrations.sms.tasks import log_sms_dispatch
from core.apps.integrations.sms.utils import render_sms_template, send_sms
from core.services import get_sms_service
from core.services.sms import MockSMSService, SMSInput

SMSLog = get_sms_log_model()


@pytest.mark.django_db
class TestSMSIntegration:
    @pytest.fixture(autouse=True)
    def sms_integration(self):
        return IntegrationFactory(
            integration_key=IntegrationKeyChoices.SMS,
            label="Dev Mock SMS",
            mock=True,
        )

    def test_sms_template_render(self):
        template = SMSTemplateFactory(
            interface_type=SMSTemplateInterfaceTypeChoices.OTP,
            template="Your code is {{ code }}",
            version="1.0.0",
        )
        assert template.version == "1.0.0"
        rendered = render_sms_template(
            SMSTemplateInterfaceTypeChoices.OTP,
            {"code": "654321"},
        )
        assert "Your code is 654321" in rendered

    def test_sms_service_mock_routing(self):
        service = get_sms_service()
        assert isinstance(service, MockSMSService)
        output = service.send(
            SMSInput(
                to="+15551234567",
                message="Your OTP is 112233",
            )
        )
        assert output.success is True
        assert (
            send_sms(
                to="+15551234567",
                message="Your OTP is 112233",
            )
            is True
        )

    def test_log_sms_dispatch_task(self):
        log_id = log_sms_dispatch(
            recipient="+15559876543",
            status=SMSLogStatusChoices.SUCCESS,
            backend="ConsoleSMSBackend",
            message="Delivered",
        )
        log = SMSLog.objects.get(id=log_id)
        assert log.recipient == "+15559876543"
        assert log.status == SMSLogStatusChoices.SUCCESS
        assert log.backend == "ConsoleSMSBackend"
