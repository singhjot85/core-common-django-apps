from unittest.mock import MagicMock, patch

import pytest
from django.core.cache import cache
from django.core.exceptions import ValidationError

from core.apps.users import get_otp_log_model, get_social_account_model, get_user_model
from core.apps.users.adapters import UsersOTPServiceLogAdapter
from core.apps.users.constants import (
    OTPChannelChoices,
    OTPDeliveryStatusChoices,
    OTPPurposeChoices,
    SocialProviderChoices,
)
from core.apps.users.services.social import GoogleAuthService, SocialAuthServiceFactory
from core.apps.users.tasks import (
    create_otp_log_task,
    send_account_unlock_email_task,
    send_otp_task,
)
from core.apps.users.utils import check_user_exists_for_otp
from core.services import get_otp_service
from core.services.otp import OTPSendInput, OTPService, OTPVerifyInput
from core.services.sms.backends import BaseSMSBackend, ConsoleSMSBackend
from core.utils.generators.username import UsernameGenerator, generate_unique_username

User = get_user_model()
SocialAccount = get_social_account_model()
OTPLog = get_otp_log_model()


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
        assert len(username) > len("jane_doe_")

    def test_generate_from_email(self):
        mock_user = MagicMock()
        mock_user.objects.filter.return_value.exists.return_value = False

        generator = UsernameGenerator(email="my.cool.email@example.com")
        username = generator.generate(user_model=mock_user)
        assert username.startswith("my_cool_email_")

    def test_generate_from_phone(self):
        mock_user = MagicMock()
        mock_user.objects.filter.return_value.exists.return_value = False

        username = generate_unique_username(
            phone_number="+1 (555) 123-4567", user_model=mock_user
        )
        assert username.startswith("user_")

    def test_generate_fallback(self):
        mock_user = MagicMock()
        mock_user.objects.filter.return_value.exists.return_value = False

        username = generate_unique_username(user_model=mock_user)
        assert username.startswith("user_")


class TestOTPServiceUnits:
    """Tests for OTP generation, caching, and verification logic."""

    def setup_method(self):
        cache.clear()

    def teardown_method(self):
        cache.clear()

    def test_generate_code_format(self):
        code = OTPService.generate_code(6)
        assert len(code) == 6
        assert code.isdigit()

    def test_hash_code_deterministic(self):
        h1 = OTPService.hash_code("123456")
        h2 = OTPService.hash_code("123456")
        assert h1 == h2
        assert len(h1) == 64

    def test_otp_verification_success(self):
        service = get_otp_service()
        identifier = "+1234567890"
        code = "654321"
        OTPService.set_otp_cache(identifier, code, timeout=300)

        res = service.verify_otp(OTPVerifyInput(identifier=identifier, code=code))
        assert res.valid is True
        assert "verified" in res.message.lower()

        # Cache should be invalidated after successful verify
        res2 = service.verify_otp(OTPVerifyInput(identifier=identifier, code=code))
        assert res2.valid is False

    def test_otp_verification_invalid_code(self):
        service = get_otp_service()
        identifier = "+1234567890"
        code = "654321"
        OTPService.set_otp_cache(identifier, code, timeout=300)

        res = service.verify_otp(OTPVerifyInput(identifier=identifier, code="000000"))
        assert res.valid is False
        assert "invalid" in res.message.lower()

    def test_otp_verification_missing_or_expired(self):
        service = get_otp_service()
        res = service.verify_otp(
            OTPVerifyInput(identifier="+9999999999", code="123456")
        )
        assert res.valid is False
        assert "expired" in res.message.lower()

    def test_otp_max_attempts_lockout(self):
        service = get_otp_service()
        identifier = "+1234567890"
        code = "654321"
        OTPService.set_otp_cache(identifier, code, timeout=300)

        # Fail 5 times
        for _ in range(5):
            service.verify_otp(OTPVerifyInput(identifier=identifier, code="999999"))

        # 6th attempt should report lockout
        res = service.verify_otp(OTPVerifyInput(identifier=identifier, code=code))
        assert res.valid is False
        assert "too many" in res.message.lower()


class TestPhoneAndEmailOTPServices:
    """Tests for users existence checks and unified channel-switching OTPService."""

    def test_phone_otp_check_user_exists(self):
        with patch.object(User.objects, "filter") as mock_filter:
            mock_filter.return_value.exists.return_value = True
            assert (
                check_user_exists_for_otp("+1555123456", OTPChannelChoices.PHONE)
                is True
            )

            mock_filter.return_value.exists.return_value = False
            assert (
                check_user_exists_for_otp("+1555999999", OTPChannelChoices.PHONE)
                is False
            )

    def test_phone_otp_deliver(self):
        mock_backend = MagicMock()
        mock_backend.return_value.send_sms.return_value = True

        service = get_otp_service()
        out = service.send_otp(
            OTPSendInput(
                identifier="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.SIGNUP,
                message="Code: 123456",
            ),
            sms_backend_class=mock_backend,
            sms_mock=False,
        )
        assert out.success is True
        mock_backend.return_value.send_sms.assert_called_once_with(
            to="+1555123456", message="Code: 123456"
        )

    def test_email_otp_check_user_exists(self):
        with patch.object(User.objects, "filter") as mock_filter:
            mock_filter.return_value.exists.return_value = True
            assert (
                check_user_exists_for_otp("test@example.com", OTPChannelChoices.EMAIL)
                is True
            )

            mock_filter.return_value.exists.return_value = False
            assert (
                check_user_exists_for_otp("nobody@example.com", OTPChannelChoices.EMAIL)
                is False
            )

    def test_email_otp_deliver_success(self, mailoutbox):
        from django.core.mail.backends.locmem import (  # noqa: PLC0415
            EmailBackend as LocMemEmailBackend,
        )

        service = get_otp_service()
        out = service.send_otp(
            OTPSendInput(
                identifier="test@example.com",
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.SIGNUP,
                message="Code: 123456",
            ),
            email_backend_class=LocMemEmailBackend,
            email_mock=False,
        )
        assert out.success is True
        assert len(mailoutbox) == 1

    def test_email_otp_deliver_failure(self):
        class _BrokenEmailBackend:
            def send_messages(self, _messages):
                raise Exception("SMTP connection failure")

        service = get_otp_service()
        out = service.send_otp(
            OTPSendInput(
                identifier="test@example.com",
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.SIGNUP,
                message="Code: 123456",
            ),
            email_backend_class=_BrokenEmailBackend,
            email_mock=False,
        )
        assert out.success is False


class TestOTPServiceChannelRouting:
    """Tests for unified OTPService channel switching."""

    def test_unsupported_channel_returns_failed_output(self):
        out = get_otp_service().send_otp(
            OTPSendInput(identifier="user@example.com", channel="carrier_pigeon")
        )
        assert out.success is False
        assert "Unsupported OTP delivery channel" in out.message

    def test_send_otp_dispatch_phone(self):
        out = get_otp_service().send_otp(
            OTPSendInput(
                identifier="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.SIGNUP,
            )
        )
        assert out.success is True
        assert out.channel == OTPChannelChoices.PHONE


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

    @patch("core.apps.users.services.social.google.google_id_token.verify_oauth2_token")
    def test_google_verify_token_success(self, mock_verify):
        mock_verify.return_value = {"sub": "123", "email": "alice@gmail.com"}
        service = GoogleAuthService()
        payload = service.verify_token("valid-token")
        assert payload["sub"] == "123"

    @patch("core.apps.users.services.social.google.google_id_token.verify_oauth2_token")
    def test_google_verify_token_failure(self, mock_verify):
        mock_verify.side_effect = Exception("Signature expired")
        service = GoogleAuthService()
        with pytest.raises(
            ValidationError, match="Invalid Google authentication token"
        ):
            service.verify_token("invalid-token")

    @patch.object(GoogleAuthService, "verify_token")
    def test_authenticate_or_register_existing_social_account(self, mock_verify):
        with patch.object(SocialAccount.objects, "filter") as mock_filter:
            mock_verify.return_value = {
                "sub": "google-123",
                "email": "alice@gmail.com",
                "given_name": "Alice",
                "family_name": "Wonderland",
            }
            mock_account = MagicMock()
            mock_account.user = User(
                id="123e4567-e89b-12d3-a456-426614174000",
                username="alice",
                email="alice@gmail.com",
            )
            mock_filter.return_value.select_related.return_value.first.return_value = (
                mock_account
            )

            service = GoogleAuthService()
            user, created = service.authenticate_or_register("valid-token")
            assert created is False
            assert user.email == "alice@gmail.com"

    @patch.object(GoogleAuthService, "verify_token")
    def test_authenticate_or_register_existing_user_by_email(self, mock_verify):
        with (
            patch.object(SocialAccount.objects, "filter") as mock_sa_filter,
            patch.object(SocialAccount.objects, "create") as mock_sa_create,
            patch.object(User.objects, "filter") as mock_user_filter,
        ):
            mock_verify.return_value = {
                "sub": "google-123",
                "email": "alice@gmail.com",
                "given_name": "Alice",
                "family_name": "Wonderland",
            }
            mock_sa_filter.return_value.select_related.return_value.first.return_value = None
            existing_user = User(
                id="123e4567-e89b-12d3-a456-426614174000",
                username="alice",
                email="alice@gmail.com",
                is_email_verified=False,
            )
            existing_user.save = MagicMock()
            mock_user_filter.return_value.first.return_value = existing_user

            service = GoogleAuthService()
            user, created = service.authenticate_or_register("valid-token")
            assert created is False
            assert user.is_email_verified is True
            existing_user.save.assert_called_once()
            mock_sa_create.assert_called_once()

    @patch.object(GoogleAuthService, "verify_token")
    def test_authenticate_or_register_new_user(self, mock_verify):
        with (
            patch.object(SocialAccount.objects, "filter") as mock_sa_filter,
            patch.object(SocialAccount.objects, "create") as mock_sa_create,
            patch.object(User.objects, "filter") as mock_user_filter,
            patch.object(User.objects, "create_user") as mock_create_user,
        ):
            mock_verify.return_value = {
                "sub": "google-456",
                "email": "bob@gmail.com",
                "given_name": "Bob",
                "family_name": "Builder",
            }
            mock_sa_filter.return_value.select_related.return_value.first.return_value = None
            mock_user_filter.return_value.first.return_value = None

            new_user = User(
                id="223e4567-e89b-12d3-a456-426614174000",
                username="bob",
                email="bob@gmail.com",
                is_email_verified=True,
            )
            mock_create_user.return_value = new_user

            service = GoogleAuthService()
            user, created = service.authenticate_or_register("valid-token")
            assert created is True
            assert user.email == "bob@gmail.com"
            mock_create_user.assert_called_once_with(
                first_name="Bob",
                last_name="Builder",
                email="bob@gmail.com",
                is_email_verified=True,
            )
            mock_sa_create.assert_called_once()


class TestSocialAuthServiceFactory:
    """Tests for SocialAuthServiceFactory."""

    def test_get_service_google(self):
        service = SocialAuthServiceFactory.get_service(SocialProviderChoices.GOOGLE)
        assert isinstance(service, GoogleAuthService)

    def test_get_service_unsupported(self):
        with pytest.raises(ValueError, match="Unsupported social auth provider"):
            SocialAuthServiceFactory.get_service("myspace")

    @patch.object(GoogleAuthService, "authenticate_or_register")
    def test_authenticate_or_register_dispatch(self, mock_auth):
        mock_user = MagicMock()
        mock_auth.return_value = (mock_user, True)
        user, created = SocialAuthServiceFactory.authenticate_or_register(
            SocialProviderChoices.GOOGLE, "valid-token"
        )
        assert created is True
        assert user == mock_user
        mock_auth.assert_called_once_with(token_str="valid-token")


class TestSMSBackends:
    """Tests for SMS backends."""

    def test_console_sms_backend(self):
        backend = ConsoleSMSBackend()
        result = backend.send_sms(to="+1234567890", message="Test code: 123456")
        assert result is True

    def test_base_sms_backend_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError):
            BaseSMSBackend()  # Can't instantiate abstract class with abstract method


class TestOTPLogServiceFunctionality:
    """Tests covering OTPLog creation, audit trail tracking, and verification marking."""

    def setup_method(self):
        cache.clear()

    def teardown_method(self):
        cache.clear()

    @patch("core.apps.users.adapters.queue_task")
    @patch.object(OTPService, "_deliver_via_channel", return_value=True)
    def test_send_otp_success_queues_sent_log(self, mock_deliver, mock_queue_task):
        service = get_otp_service(log_adapter=UsersOTPServiceLogAdapter())
        mock_exists = MagicMock(return_value=True)
        out = service.send_otp(
            OTPSendInput(
                identifier="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.LOGIN,
            ),
            existence_checker=mock_exists,
        )

        assert out.success is True
        mock_exists.assert_called_once_with("+1555123456", OTPChannelChoices.PHONE)
        mock_deliver.assert_called_once()
        mock_queue_task.assert_called_once()
        task_name = mock_queue_task.call_args[0][0]
        task_args = mock_queue_task.call_args[1]["task_args"]
        task_kwargs = mock_queue_task.call_args[1]["task_kwargs"]

        assert task_name == "core.apps.users.tasks.create_otp_log_task"
        assert task_args == ("+1555123456",)
        assert task_kwargs["recipient"] == "+1555123456"
        assert task_kwargs["status"] == OTPDeliveryStatusChoices.SENT.value
        assert task_kwargs["channel"] == OTPChannelChoices.PHONE
        assert task_kwargs["purpose"] == OTPPurposeChoices.LOGIN
        assert "successfully" in task_kwargs["message"]

    @patch("core.apps.users.adapters.queue_task")
    @patch.object(OTPService, "_deliver_via_channel")
    def test_send_otp_user_not_found_queues_failed_log(
        self, mock_deliver, mock_queue_task
    ):
        service = get_otp_service(log_adapter=UsersOTPServiceLogAdapter())
        out = service.send_otp(
            OTPSendInput(
                identifier="+1555000000",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.LOGIN,
            ),
            existence_checker=MagicMock(return_value=False),
        )

        assert out.success is False
        mock_deliver.assert_not_called()
        mock_queue_task.assert_called_once()
        task_kwargs = mock_queue_task.call_args[1]["task_kwargs"]
        assert task_kwargs["status"] == OTPDeliveryStatusChoices.FAILED.value
        assert "No user found" in task_kwargs["message"]
        assert "traceback" in task_kwargs

    @patch("core.apps.users.adapters.queue_task")
    @patch.object(OTPService, "_deliver_via_channel", return_value=False)
    def test_send_otp_delivery_failure_queues_failed_log(
        self, mock_deliver, mock_queue_task
    ):
        service = get_otp_service(log_adapter=UsersOTPServiceLogAdapter())
        mock_exists = MagicMock()
        out = service.send_otp(
            OTPSendInput(
                identifier="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.SIGNUP,
            ),
            existence_checker=mock_exists,
        )

        assert out.success is False
        mock_exists.assert_not_called()
        mock_queue_task.assert_called_once()
        task_kwargs = mock_queue_task.call_args[1]["task_kwargs"]
        assert task_kwargs["status"] == OTPDeliveryStatusChoices.FAILED.value
        assert "Failed to deliver" in task_kwargs["message"]

    @patch("core.apps.users.adapters.queue_task")
    @patch.object(
        OTPService, "_deliver_via_channel", side_effect=RuntimeError("SMS Gateway 500")
    )
    def test_send_otp_delivery_exception_queues_failed_log(
        self, mock_deliver, mock_queue_task
    ):
        service = get_otp_service(log_adapter=UsersOTPServiceLogAdapter())
        out = service.send_otp(
            OTPSendInput(
                identifier="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.SIGNUP,
            )
        )

        assert out.success is False
        mock_queue_task.assert_called_once()
        task_kwargs = mock_queue_task.call_args[1]["task_kwargs"]
        assert task_kwargs["status"] == OTPDeliveryStatusChoices.FAILED.value
        assert "SMS Gateway 500" in task_kwargs["message"]

    def test_mark_otp_log_verified_success(self):
        with patch.object(OTPLog.objects, "filter") as mock_filter:
            mock_log = MagicMock()
            mock_log.recipient = "+1555123456"
            mock_log.status = OTPDeliveryStatusChoices.SENT.value
            mock_filter.return_value.order_by.return_value.first.return_value = mock_log

            updated = UsersOTPServiceLogAdapter._mark_otp_log_verified("+1555123456")

            assert updated is mock_log
            assert mock_log.status == OTPDeliveryStatusChoices.VERIFIED.value
            assert "verified successfully" in mock_log.message
            mock_log.save.assert_called_once()

    def test_mark_otp_log_verified_case_insensitive(self):
        with patch.object(OTPLog.objects, "filter") as mock_filter:
            mock_log = MagicMock()
            mock_filter.return_value.order_by.return_value.first.return_value = mock_log

            UsersOTPServiceLogAdapter._mark_otp_log_verified("Alice@EXAMPLE.com ")

            mock_filter.assert_called_once()
            filter_kwargs = mock_filter.call_args[1]
            assert filter_kwargs["recipient__iexact"] == "Alice@EXAMPLE.com"
            assert filter_kwargs["status"] == OTPDeliveryStatusChoices.SENT.value

    def test_mark_otp_log_verified_not_found(self):
        with patch.object(OTPLog.objects, "filter") as mock_filter:
            mock_filter.return_value.order_by.return_value.first.return_value = None

            updated = UsersOTPServiceLogAdapter._mark_otp_log_verified("+1555999999")

            assert updated is None

    def test_mark_otp_log_verified_handles_exception_gracefully(self):
        with patch.object(
            OTPLog.objects, "filter", side_effect=Exception("DB connection dropped")
        ):
            updated = UsersOTPServiceLogAdapter._mark_otp_log_verified("+1555123456")
            assert updated is None

    def test_create_otp_log_task_execution(self):
        with patch.object(OTPLog.objects, "create") as mock_create:
            result = create_otp_log_task(
                identifier="+1555123456",
                recipient="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.LOGIN,
                status=OTPDeliveryStatusChoices.SENT.value,
                message="OTP dispatched successfully.",
                traceback="",
            )

            assert "created successfully" in result
            mock_create.assert_called_once_with(
                recipient="+1555123456",
                channel=OTPChannelChoices.PHONE,
                purpose=OTPPurposeChoices.LOGIN,
                status=OTPDeliveryStatusChoices.SENT.value,
                message="OTP dispatched successfully.",
                traceback="",
            )

    def test_create_otp_log_task_with_recipient_only(self):
        with patch.object(OTPLog.objects, "create") as mock_create:
            result = create_otp_log_task(
                recipient="test@example.com",
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.SIGNUP,
                status=OTPDeliveryStatusChoices.SENT.value,
            )

            assert "created successfully" in result
            mock_create.assert_called_once_with(
                recipient="test@example.com",
                channel=OTPChannelChoices.EMAIL,
                purpose=OTPPurposeChoices.SIGNUP,
                status=OTPDeliveryStatusChoices.SENT.value,
                message="",
                traceback="",
            )

    @patch("core.apps.users.tasks.get_otp_service")
    def test_send_otp_task_execution(self, mock_get_otp):
        mock_otp_service = mock_get_otp.return_value
        result = send_otp_task(
            identifier="+1555123456",
            channel=OTPChannelChoices.PHONE,
            purpose=OTPPurposeChoices.LOGIN,
        )

        assert "sent successfully" in result
        send_input = mock_otp_service.send_otp.call_args[0][0]
        assert send_input.identifier == "+1555123456"
        assert send_input.channel == OTPChannelChoices.PHONE
        assert send_input.purpose == OTPPurposeChoices.LOGIN

    def test_send_account_unlock_email_task_uses_email_service(self, capsys):
        import uuid  # noqa: PLC0415

        result = send_account_unlock_email_task(
            user_id=str(uuid.uuid4()),
            token="tok-123",
            recipient_email="unlock@example.com",
        )
        assert "Unlock email sent to unlock@example.com" in result
        captured = capsys.readouterr()
        assert "Action Required: Unlock Your Account" in captured.out
