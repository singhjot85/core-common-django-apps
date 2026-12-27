"""Unit tests for users app services, OTP helpers, tasks, and OTPLog append-only model."""

import uuid
from unittest.mock import MagicMock, patch

import pytest
from django.core.cache import cache
from django.core.exceptions import ValidationError

from core.apps.communications.constants import EmailTemplateInterfaceTypeChoices
from core.apps.communications.factories import EmailTemplateFactory, SMSTemplateFactory
from core.apps.users import get_otp_log_model, get_social_account_model, get_user_model
from core.apps.users.constants import (
    OTPChannelChoices,
    OTPDeliveryStatusChoices,
    OTPPurposeChoices,
    SocialProviderChoices,
)
from core.apps.users.factories import UserFactory
from core.apps.users.services.social import GoogleAuthService, SocialAuthServiceFactory
from core.apps.users.tasks import send_account_unlock_email_task, send_otp_task
from core.apps.users.utils import (
    OTP_NAMESPACE,
    check_user_exists_for_otp,
    deliver_otp,
    get_otp_template_key,
    get_unlock_url,
)
from core.services.otp import SendOTPOutput, VerifyOTPService
from core.services.registry import service_log_registry
from core.services.sms.backends import BaseSMSBackend, ConsoleSMSBackend
from core.utils.generators.username import UsernameGenerator, generate_unique_username

User = get_user_model()
SocialAccount = get_social_account_model()
OTPLog = get_otp_log_model()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


class TestUsernameGeneratorService:
    """Tests for UsernameGenerator class and auto-generation strategy."""

    def test_generator_class_instantiation(self):
        generator = UsernameGenerator(
            first_name="John",
            last_name="Smith",
            email="john@example.com",
            phone_number="+1555123456",
        )
        assert generator.first_name == "John"
        assert generator.last_name == "Smith"
        assert generator.build_base_slug() == "john_smith"

    def test_generate_from_first_and_last_name(self):
        mock_user = MagicMock()
        mock_user.objects.filter.return_value.exists.return_value = False
        username = generate_unique_username(
            first_name="Jane", last_name="Doe", user_model=mock_user
        )
        assert username.startswith("jane_doe_")

    def test_generate_from_email(self):
        mock_user = MagicMock()
        mock_user.objects.filter.return_value.exists.return_value = False
        username = UsernameGenerator(email="my.cool.email@example.com").generate(
            user_model=mock_user
        )
        assert username.startswith("my_cool_email_")

    def test_generate_from_phone_and_fallback(self):
        mock_user = MagicMock()
        mock_user.objects.filter.return_value.exists.return_value = False
        assert generate_unique_username(
            phone_number="+1 (555) 123-4567", user_model=mock_user
        ).startswith("user_")
        assert generate_unique_username(user_model=mock_user).startswith("user_")


@pytest.mark.django_db
class TestUsersOTPHelpersAndTasks:
    """Tests for users OTP existence checks, template delivery, tasks, and OTPLog."""

    def test_otp_log_registered_in_service_log_registry(self):
        """UsersConfig.ready() registers users.otplog."""
        assert service_log_registry.get("users.otplog") is OTPLog

    def test_otp_log_record_service_log_is_append_only(self):
        """record_service_log always inserts a new row sharing the same reference_id."""
        ref = str(uuid.uuid4())
        sent = OTPLog.record_service_log(
            {"identifier": "a@example.com", "channel": "email", "purpose": "login"},
            {"reference_id": ref, "status": "sent", "message": "Sent"},
        )
        verified = OTPLog.record_service_log(
            {"identifier": "a@example.com", "channel": "email", "purpose": "login"},
            {"reference_id": ref, "status": "verified", "message": "Verified"},
        )
        assert sent.pk != verified.pk
        assert sent.reference_id == verified.reference_id == ref
        assert sent.status == OTPDeliveryStatusChoices.SENT.value
        assert verified.status == OTPDeliveryStatusChoices.VERIFIED.value

    def test_check_user_exists_for_otp(self):
        """check_user_exists_for_otp matches email case-insensitively and phone in E.164."""
        UserFactory(email="exists@example.com", phone_number="+12025550101")
        assert (
            check_user_exists_for_otp("EXISTS@example.com", OTPChannelChoices.EMAIL)
            is True
        )
        assert (
            check_user_exists_for_otp("missing@example.com", OTPChannelChoices.EMAIL)
            is False
        )
        assert (
            check_user_exists_for_otp("+1 202 555 0101", OTPChannelChoices.PHONE)
            is True
        )
        assert (
            check_user_exists_for_otp("+12025550199", OTPChannelChoices.PHONE) is False
        )

    def test_get_otp_template_key_and_unlock_url(self, settings):
        """Template key helper rejects unknown channels and builds unlock URL."""
        settings.FRONTEND_URL = "https://app.example.test"
        assert get_otp_template_key(OTPChannelChoices.EMAIL) == "otp_send"
        assert get_otp_template_key(OTPChannelChoices.PHONE) == "otp_send"
        with pytest.raises(ValueError, match="Unsupported OTP channel"):
            get_otp_template_key("pigeon")
        assert get_unlock_url("tok-abc").endswith("/auth/unlock/?token=tok-abc")

    def test_deliver_otp_routes_email_and_sms(self, settings, mailoutbox):
        """deliver_otp renders templates and routes to communications send_email/send_sms."""
        comms = dict(getattr(settings, "CORE_COMMUNICATIONS_SETTINGS", {}))
        comms["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
        settings.CORE_COMMUNICATIONS_SETTINGS = comms

        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_SEND,
            subject="Your OTP",
            template="Code: {{ code }} ({{ expiry_minutes }}m)",
            html_template="<p>Code: {{ code }}</p>",
        )
        SMSTemplateFactory(
            interface_type="otp_send",
            template="SMS code {{ code }}",
        )

        email_out = deliver_otp(
            code="123456",
            identifier="user@example.com",
            channel=OTPChannelChoices.EMAIL,
            template_key="otp_send",
            expiry_seconds=300,
        )
        assert email_out.success is True
        assert len(mailoutbox) == 1
        assert "123456" in mailoutbox[0].body

        sms_out = deliver_otp(
            code="654321",
            identifier="+15551234567",
            channel=OTPChannelChoices.PHONE,
            template_key="otp_send",
            expiry_seconds=300,
        )
        assert sms_out.success is True

        with pytest.raises(ValueError, match="Unsupported OTP channel"):
            deliver_otp(
                code="111111",
                identifier="x",
                channel="fax",
                template_key="otp_send",
                expiry_seconds=300,
            )

    def test_send_otp_task_and_log_persistence(
        self, settings, mailoutbox, run_on_commit
    ):
        """send_otp_task checks user existence, sends OTP email, and appends OTPLog."""
        comms = dict(getattr(settings, "CORE_COMMUNICATIONS_SETTINGS", {}))
        comms["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
        settings.CORE_COMMUNICATIONS_SETTINGS = comms

        UserFactory(email="otpuser@example.com")
        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.OTP_SEND,
            subject="Login Code",
            template="Your code is {{ code }}",
            html_template="<p>{{ code }}</p>",
        )

        with run_on_commit():
            result = send_otp_task(
                identifier="otpuser@example.com",
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.LOGIN,
            )

        assert "sent successfully" in result
        assert len(mailoutbox) == 1
        log = OTPLog.objects.filter(recipient="otpuser@example.com").last()
        assert log is not None
        assert log.status == OTPDeliveryStatusChoices.SENT.value
        assert log.reference_id is not None

        # VerifyOTPService reads the same cached reference_id
        cached_ref = VerifyOTPService.get_reference_id(
            "otpuser@example.com", namespace=OTP_NAMESPACE
        )
        assert cached_ref == log.reference_id

    def test_send_otp_task_raises_when_service_fails(self):
        """send_otp_task retries when SendOTPService returns success=False."""
        UserFactory(email="failotp@example.com")
        fake_service = MagicMock(
            send=MagicMock(
                return_value=SendOTPOutput(
                    success=False, status="failed", message="boom"
                )
            )
        )
        with (
            patch(
                "core.apps.users.tasks.get_send_otp_service",
                return_value=fake_service,
            ),
            pytest.raises(RuntimeError, match="boom"),
        ):
            send_otp_task(
                identifier="failotp@example.com",
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.LOGIN,
            )

    def test_send_account_unlock_email_task_uses_communications(
        self, settings, mailoutbox
    ):
        """send_account_unlock_email_task renders account_unlock template via communications."""
        settings.FRONTEND_URL = "https://app.example.test"
        comms = dict(getattr(settings, "CORE_COMMUNICATIONS_SETTINGS", {}))
        comms["EMAIL_BACKEND"] = "django.core.mail.backends.locmem.EmailBackend"
        settings.CORE_COMMUNICATIONS_SETTINGS = comms

        EmailTemplateFactory(
            interface_type=EmailTemplateInterfaceTypeChoices.ACCOUNT_UNLOCK,
            subject="Action Required: Unlock Your Account",
            template="Unlock here: {{ unlock_url }}",
            html_template='<a href="{{ unlock_url }}">Unlock</a>',
        )

        result = send_account_unlock_email_task(
            user_id=str(uuid.uuid4()),
            token="tok-123",
            recipient_email="unlock@example.com",
        )
        assert "Unlock email sent to unlock@example.com" in result
        assert len(mailoutbox) == 1
        assert "tok-123" in mailoutbox[0].body


class TestSocialAuthServices:
    """Tests for social authentication service strategies."""

    def test_google_auth_service_provider(self):
        service = GoogleAuthService()
        assert service.provider == SocialProviderChoices.GOOGLE

    def test_google_extract_user_claims(self):
        service = GoogleAuthService()
        payload = {
            "sub": "google-12345",
            "email": "user@gmail.com",
            "given_name": "Alice",
            "family_name": "Wonderland",
            "name": "Alice Wonderland",
            "picture": "https://example.com/alice.jpg",
        }
        uid, email, first, last, extra = service.extract_user_claims(payload)
        assert uid == "google-12345"
        assert email == "user@gmail.com"
        assert first == "Alice"
        assert last == "Wonderland"
        assert extra["picture"] == "https://example.com/alice.jpg"

    @patch(
        "core.apps.users.services.social.google._get_google_client_id",
        return_value="client-id-123",
    )
    @patch("core.apps.users.services.social.google.google_id_token.verify_oauth2_token")
    def test_google_verify_token_success_and_failure(self, mock_verify, mock_client_id):
        mock_verify.return_value = {"sub": "123", "email": "alice@gmail.com"}
        service = GoogleAuthService()
        assert service.verify_token("valid-token")["sub"] == "123"
        mock_client_id.assert_called()

        mock_verify.side_effect = Exception("Signature expired")
        with pytest.raises(
            ValidationError, match="Invalid Google authentication token"
        ):
            service.verify_token("invalid-token")

    def test_google_verify_token_fails_closed_without_integration(self):
        from unittest.mock import MagicMock  # noqa: PLC0415

        service = GoogleAuthService()
        missing_model = MagicMock()
        missing_model.objects.get.side_effect = LookupError("missing")
        with (
            patch(
                "core.apps.users.services.social.google.get_integration_model",
                return_value=missing_model,
            ),
            pytest.raises(ValidationError, match="not configured"),
        ):
            service.verify_token("valid-token")

    def test_provider_choices_and_registry_contributions(self):
        from core.apps.communications.constants import (  # noqa: PLC0415
            CommunicationCredentialsNameChoices,
            CommunicationIntegrationKeyChoices,
        )
        from core.apps.integrations.constants import (  # noqa: PLC0415
            CredentialsNameChoices,
            IntegrationKeyChoices,
        )
        from core.apps.integrations.payments.constants import (  # noqa: PLC0415
            PaymentGatewayChoices,
        )
        from core.apps.users.constants import (  # noqa: PLC0415
            UsersCredentialsNameChoices,
            UsersIntegrationKeyChoices,
        )

        assert [choice[0] for choice in SocialProviderChoices.choices] == ["google"]
        assert [choice[0] for choice in PaymentGatewayChoices.choices] == ["test"]
        assert UsersIntegrationKeyChoices.GOOGLE_AUTH in dict(
            IntegrationKeyChoices.choices
        )
        assert UsersCredentialsNameChoices.GOOGLE_AUTH in dict(
            CredentialsNameChoices.choices
        )
        assert CommunicationIntegrationKeyChoices.TWILIO_SMS in dict(
            IntegrationKeyChoices.choices
        )
        assert CommunicationCredentialsNameChoices.TWILIO_SMS in dict(
            CredentialsNameChoices.choices
        )

    def test_social_auth_service_factory(self):
        assert isinstance(
            SocialAuthServiceFactory.get_service(SocialProviderChoices.GOOGLE),
            GoogleAuthService,
        )
        with pytest.raises(ValueError, match="Unsupported social auth provider"):
            SocialAuthServiceFactory.get_service("myspace")


class TestSMSBackendsBasic:
    """Tests for ConsoleSMSBackend and abstract BaseSMSBackend."""

    def test_console_sms_backend(self):
        assert ConsoleSMSBackend().send_sms(to="+1234567890", message="Test") is True

    def test_base_sms_backend_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError):
            BaseSMSBackend()
