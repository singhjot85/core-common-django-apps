"""Tests for Integrations models, credentials, PEM validation, and compatibility facades."""

import datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import models
from django.utils import timezone

from core.apps.communications.constants import (
    EmailTemplateInterfaceTypeChoices,
    SMSTemplateInterfaceTypeChoices,
)
from core.apps.communications.factories import EmailTemplateFactory, SMSTemplateFactory
from core.apps.communications.utils import send_email, send_sms
from core.apps.integrations import get_credentials_manager_model
from core.apps.integrations.constants import (
    CredentialsNameChoices,
    DefaultCredentialsNameChoices,
    DefaultIntegrationKeyChoices,
    IntegrationKeyChoices,
)
from core.apps.integrations.factories import (
    CredentialsManagerFactory,
    IntegrationFactory,
)
from core.apps.integrations.validators import (
    MAX_CREDENTIAL_FILE_SIZE_BYTES,
    validate_credential_pem_file,
)
from core.services.base import BaseService

CredentialsManager = get_credentials_manager_model()


def _generate_test_cert_pem() -> bytes:
    """Generate a self-signed X.509 certificate in PEM format for validator tests."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "test.example.local")]
    )
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(private_key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM)


class TestCredentialPemValidator:
    """Verify PEM content and size validation without trusting file extensions."""

    def test_valid_certificate_pem_accepted(self) -> None:
        """A well-formed X.509 certificate PEM passes validation."""
        cert_file = SimpleUploadedFile("cert.pem", _generate_test_cert_pem())

        validate_credential_pem_file(cert_file)

    def test_valid_private_key_pem_accepted(self) -> None:
        """A valid RSA private key PEM passes validation."""
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        key_file = SimpleUploadedFile("key.pem", pem)

        validate_credential_pem_file(key_file)

    def test_non_pem_content_with_pem_extension_rejected(self) -> None:
        """Arbitrary text disguised with a .pem extension fails validation."""
        fake_file = SimpleUploadedFile("fake.pem", b"not actually a pem file")

        with pytest.raises(ValidationError, match="valid PEM"):
            validate_credential_pem_file(fake_file)

    def test_empty_file_rejected(self) -> None:
        """Empty credential files fail validation."""
        empty_file = SimpleUploadedFile("empty.pem", b"   ")

        with pytest.raises(ValidationError, match="must not be empty"):
            validate_credential_pem_file(empty_file)

    def test_oversized_file_rejected(self) -> None:
        """Files exceeding MAX_CREDENTIAL_FILE_SIZE_BYTES are rejected."""
        huge_file = SimpleUploadedFile(
            "huge.pem", b"x" * (MAX_CREDENTIAL_FILE_SIZE_BYTES + 1)
        )

        with pytest.raises(ValidationError, match="maximum size"):
            validate_credential_pem_file(huge_file)

    def test_unsupported_pem_label_rejected(self) -> None:
        """Unknown PEM block types are rejected even when base64-encoded."""
        bad_label = b"-----BEGIN MAGIC BLOB-----\nAQIDBA==\n-----END MAGIC BLOB-----\n"
        bad_file = SimpleUploadedFile("blob.pem", bad_label)

        with pytest.raises(ValidationError, match="Unsupported PEM block"):
            validate_credential_pem_file(bad_file)

    def test_non_ascii_content_rejected(self) -> None:
        """Binary or non-ASCII payloads fail validation cleanly."""
        binary_file = SimpleUploadedFile("bin.pem", b"\xff\xfe\xfd")

        with pytest.raises(ValidationError, match="ASCII"):
            validate_credential_pem_file(binary_file)


@pytest.mark.django_db
class TestIntegrationsModels:
    """Verify CredentialsManager, Integration, and legacy facade re-exports."""

    def test_credentials_manager_lifecycle(self):
        """CredentialsManager stores provider details and builds schema-aware file paths."""
        creds = CredentialsManagerFactory(
            name=DefaultCredentialsNameChoices.TEST,
            details={
                "account_sid": "AC123",
                "auth_token": "mock_token",
            },  # pragma: allowlist secret
        )
        assert creds.name == DefaultCredentialsNameChoices.TEST
        assert creds.details["account_sid"] == "AC123"
        assert str(creds) == f"{creds.get_name_display()} ({creds.pk})"
        assert "mock_token" not in str(creds)

        path = CredentialsManager.CREDENTIAL_FILE_CALLABLE(creds, "cert.pem")
        assert "credentials/test_cert.pem" in path

    def test_get_and_set_credentials_round_trip(self):
        """get_credentials and set_credentials persist and return decrypted dicts."""
        creds = CredentialsManagerFactory(
            details={"api_key": "initial"}  # pragma: allowlist secret
        )

        creds.set_credentials(
            {"api_key": "updated", "retries": 2}  # pragma: allowlist secret
        )
        reloaded = CredentialsManager.objects.get(pk=creds.pk)

        assert reloaded.get_credentials() == {
            "api_key": "updated",  # pragma: allowlist secret
            "retries": 2,
        }
        assert "updated" not in str(reloaded)

    def test_integration_lifecycle(self):
        """Integration links provider capability keys to tenant credentials."""
        creds = CredentialsManagerFactory(
            name=DefaultCredentialsNameChoices.TEST,
            details={"api_key": "SG.mock_key"},  # pragma: allowlist secret
        )
        integration = IntegrationFactory(
            integration_key=DefaultIntegrationKeyChoices.TEST,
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

    def test_lazy_dynamic_choices_accept_host_contributions(self):
        """IntegrationKeyChoices and CredentialsNameChoices accept custom entries."""

        class CustomIntegrationKeys(models.TextChoices):
            CUSTOM_MAP = "custom.maps", "Custom Maps"

        class CustomCredNames(models.TextChoices):
            CUSTOM_VENDOR = "custom_vendor", "Custom Vendor"

        IntegrationKeyChoices.contribute(CustomIntegrationKeys)
        CredentialsNameChoices.contribute(CustomCredNames)

        integration_keys = dict(IntegrationKeyChoices.choices)
        cred_names = dict(CredentialsNameChoices.choices)

        assert DefaultIntegrationKeyChoices.TEST in integration_keys
        assert "custom.maps" in integration_keys
        assert DefaultCredentialsNameChoices.TEST in cred_names
        assert "custom_vendor" in cred_names

    def test_integration_get_credentials_fetches_fresh_and_validates_state(self):
        """Integration.get_credentials() bypasses instance caches and validates expiry."""
        creds = CredentialsManagerFactory(
            details={"api_key": "v1-secret"}  # pragma: allowlist secret
        )
        integration = IntegrationFactory(credentials=creds)

        assert integration.get_credentials() == {
            "api_key": "v1-secret"  # pragma: allowlist secret
        }

        # Update DB via a separate instance so integration's cached FK / plaintext is stale.
        other = CredentialsManager.objects.get(pk=creds.pk)
        other.set_credentials({"api_key": "v2-secret"})  # pragma: allowlist secret

        assert integration.get_credentials() == {
            "api_key": "v2-secret"  # pragma: allowlist secret
        }

        service = BaseService()
        service._integration = integration
        assert service.get_credentials() == {
            "api_key": "v2-secret"  # pragma: allowlist secret
        }
        assert not hasattr(service, "credentials")

        # Expired credentials fail explicitly.
        other.expires_on = timezone.now() - datetime.timedelta(minutes=1)
        other.save(update_fields=["expires_on"])
        with pytest.raises(ValueError, match="expired"):
            integration.get_credentials()

        # Missing credentials fail explicitly.
        unlinked = IntegrationFactory(credentials=None)
        with pytest.raises(ValueError, match="no linked credentials"):
            unlinked.get_credentials()

    def test_communications_send_email_and_sms_helpers(self, settings, mailoutbox):
        """Communications template helpers dispatch email and SMS cleanly."""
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
