import pytest

from core.apps.integrations.constants import (
    CredentialsNameChoices,
    IntegrationKeyChoices,
)
from core.apps.integrations.email import get_email_log_model
from core.apps.integrations.email.constants import (
    EmailLogStatusChoices,
    EmailTemplateInterfaceTypeChoices,
)
from core.apps.integrations.email.factories import EmailTemplateFactory
from core.apps.integrations.email.tasks import log_email_dispatch
from core.apps.integrations.email.utils import render_email_template, send_email
from core.apps.integrations.factories import (
    CredentialsManagerFactory,
    IntegrationFactory,
)
from core.services import get_email_service
from core.services.email import EmailInput, EmailService, MockEmailService

EmailLog = get_email_log_model()


@pytest.mark.django_db
class TestEmailIntegration:
    @pytest.fixture(autouse=True)
    def email_integration(self):
        return IntegrationFactory(
            integration_key=IntegrationKeyChoices.EMAIL,
            label="Dev Mock Email",
            mock=True,
        )

    def test_email_template_render(self):
        template = EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.AUTH,
            subject="Welcome {{ name }}",
            template="Hello {{ name }}, your code is {{ code }}.",
            html_template="<p>Hello {{ name }}, your code is {{ code }}.</p>",
            version="1.0.0",
        )
        assert template.version == "1.0.0"
        subject, plain, html = render_email_template(
            EmailTemplateInterfaceTypeChoices.AUTH,
            {"name": "Alice", "code": "123456"},
        )
        assert "Welcome Alice" in subject
        assert "Hello Alice, your code is 123456." in plain
        assert "<p>Hello Alice" in html

    def test_email_service_mock_routing(self):
        service = get_email_service()
        assert isinstance(service, MockEmailService)
        output = service.send(
            EmailInput(
                to="test@example.com",
                subject="Test Mock",
                plain_body="Body",
            )
        )
        assert output.success is True
        assert (
            send_email(
                to="test@example.com",
                subject="Test Mock Facade",
                plain_body="Body",
            )
            is True
        )

    def test_email_service_live_routing_and_credentials_from_db(
        self, email_integration
    ):
        creds = CredentialsManagerFactory(
            name=CredentialsNameChoices.SENDGRID,
            details={"api_key": "SG.db_key"},  # pragma: allowlist secret
        )
        email_integration.mock = False
        email_integration.credentials = creds
        email_integration.save(update_fields=["mock", "credentials"])

        service = get_email_service()
        assert isinstance(service, EmailService)
        expected_creds = {"api_key": "SG.db_key"}  # pragma: allowlist secret
        assert service.credentials == expected_creds

    def test_log_email_dispatch_task(self):
        log_id = log_email_dispatch(
            recipient="audit@example.com",
            subject="Test Dispatch",
            status=EmailLogStatusChoices.SUCCESS,
            backend="ConsoleEmailBackend",
            message="Sent successfully",
        )
        log = EmailLog.objects.get(id=log_id)
        assert log.recipient == "audit@example.com"
        assert log.status == EmailLogStatusChoices.SUCCESS
        assert log.backend == "ConsoleEmailBackend"
