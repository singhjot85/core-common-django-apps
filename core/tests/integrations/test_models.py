"""Tests for Integrations models, credentials, and communications compatibility facades."""

import pytest

from core.apps.communications.constants import (
    EmailTemplateInterfaceTypeChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.apps.communications.factories import EmailTemplateFactory, SMSTemplateFactory
from core.apps.integrations import get_credentials_manager_model
from core.apps.integrations.constants import (
    CredentialsNameChoices,
    IntegrationKeyChoices,
)
from core.apps.integrations.factories import (
    CredentialsManagerFactory,
    IntegrationFactory,
)
from core.apps.integrations.utils import send_email, send_sms

CredentialsManager = get_credentials_manager_model()


@pytest.mark.django_db
class TestIntegrationsModels:
    """Verify CredentialsManager, Integration, and legacy facade re-exports."""

    def test_credentials_manager_lifecycle(self):
        """CredentialsManager stores provider details and builds schema-aware file paths."""
        creds = CredentialsManagerFactory(
            name=CredentialsNameChoices.TWILIO,
            details={
                "account_sid": "AC123",
                "auth_token": "mock_token",
            },  # pragma: allowlist secret
        )
        assert creds.name == CredentialsNameChoices.TWILIO
        assert creds.details["account_sid"] == "AC123"
        assert str(creds) == f"{creds.get_name_display()} ({creds.pk})"

        path = CredentialsManager.CREDENTIAL_FILE_CALLABLE(creds, "cert.pem")
        assert "credentials/twilio_cert.pem" in path

    def test_integration_lifecycle(self):
        """Integration links provider capability keys to tenant credentials."""
        creds = CredentialsManagerFactory(
            name=CredentialsNameChoices.SENDGRID,
            details={"api_key": "SG.mock_key"},  # pragma: allowlist secret
        )
        integration = IntegrationFactory(
            integration_key=IntegrationKeyChoices.SENDGRID_EMAIL,
            label="Corporate SendGrid",
            credentials=creds,
            mock=True,
            has_webhooks=True,
        )
        assert integration.mock is True
        assert integration.has_webhooks is True
        assert integration.credentials == creds
        assert (
            str(integration)
            == f"Corporate SendGrid ({integration.get_integration_key_display()})"
        )

    def test_send_email_and_sms_facades(self, settings, mailoutbox):
        """Compatibility re-exports delegate to communications template helpers."""
        comms = dict(getattr(settings, "CORE_COMMUNICATIONS_SETTINGS", {}))
        comms["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
        settings.CORE_COMMUNICATIONS_SETTINGS = comms

        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.GENERAL,
            subject="Hello {{ name }}",
            template="Test message for {{ name }}",
            html_template="<p>Test message for {{ name }}</p>",
        )
        SMSTemplateFactory(
            interface_type=SMSTemplateInterfaceTypeChoices.GENERAL,
            template="Test SMS {{ code }}",
        )

        email_result = send_email(
            "user@example.com",
            EmailTemplateInterfaceTypeChoices.GENERAL,
            {"name": "Alice"},
        )
        assert email_result.success is True
        assert len(mailoutbox) == 1

        sms_result = send_sms(
            "+15550001111",
            SMSTemplateInterfaceTypeChoices.GENERAL,
            {"code": "123456"},
        )
        assert sms_result.success is True
