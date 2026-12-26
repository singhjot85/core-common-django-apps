from unittest.mock import patch

import pytest
from django.test import override_settings
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIRequestFactory

from core.apps.users import get_user_model
from core.apps.users.api.views import (
    EmailOTPAuthViewSet,
    GoogleLoginView,
    PasswordAuthViewSet,
    SMSOTPAuthViewSet,
)
from core.apps.users.constants import OTPPurposeChoices
from core.apps.users.factories import UserFactory
from core.services.otp import OTPVerifyOutput
from core.utils.views.template import _get_next_from_request, get_auth_redirect_url

User = get_user_model()


class TestUsersViews:
    """Tests for Users API endpoints."""

    def setup_method(self):
        self.factory = APIRequestFactory()

    @pytest.mark.django_db
    @patch(
        "core.apps.crm.adapters.UserCustomerAdapter.get",
        return_value={},
    )
    @patch(
        "core.apps.crm.adapters.UserCustomerAdapter.create",
        return_value={},
    )
    @patch.object(User.objects, "filter")
    @patch("core.apps.users.api.views.get_jwt_tokens_for_user")
    @patch.object(User.objects, "create_user")
    def test_signup_view_success(
        self,
        mock_create_user,
        mock_jwt,
        mock_filter,
        mock_customer,
        mock_get_customer,
    ):
        mock_filter.return_value.exists.return_value = False
        mock_user = User(
            id="123e4567-e89b-12d3-a456-426614174000",
            username="john_doe",
            email="john@example.com",
        )
        mock_create_user.return_value = mock_user
        mock_jwt.return_value = {"access": "access-xyz", "refresh": "refresh-xyz"}

        view = PasswordAuthViewSet.as_view({"post": "signup"})
        request = self.factory.post(
            "/api/users/v1/auth/password/signup/",
            {
                "first_name": "John",
                "last_name": "Doe",
                "username": "john_doe",
                "email": "john@example.com",
                "password": "Password123!",  # pragma: allowlist secret
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_201_CREATED
        assert "access" in response.data
        assert "user" in response.data

    def test_otp_send_view_invalid_format_returns_400(self):
        email_view = EmailOTPAuthViewSet.as_view({"post": "send"})
        req_email = self.factory.post(
            "/api/users/v1/auth/otp/email/send/",
            {"email": "invalid-email"},
            format="json",
        )
        res_email = email_view(req_email)
        assert res_email.status_code == status.HTTP_400_BAD_REQUEST

        sms_view = SMSOTPAuthViewSet.as_view({"post": "send"})
        req_sms = self.factory.post(
            "/api/users/v1/auth/otp/sms/send/",
            {"phone_number": "invalid-phone"},
            format="json",
        )
        res_sms = sms_view(req_sms)
        assert res_sms.status_code == status.HTTP_400_BAD_REQUEST

    @patch("core.apps.users.api.serializers.base.queue_task")
    def test_otp_send_view_valid_format_returns_202_accepted(self, mock_queue_task):
        view = SMSOTPAuthViewSet.as_view({"post": "send"})
        request = self.factory.post(
            "/api/users/v1/auth/otp/sms/send/",
            {
                "phone_number": "+12025550123",
                "purpose": OTPPurposeChoices.LOGIN,
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_202_ACCEPTED
        assert "detail" in response.data
        # Ensure task was queued
        assert mock_queue_task.called

    @patch("core.services.otp.service.send_otp.SendOTPService.send")
    @patch("core.apps.users.api.serializers.base.queue_task")
    def test_otp_send_view_queue_failure_does_not_execute_sync_fallback(
        self, mock_queue_task, mock_send_otp
    ):
        mock_queue_task.side_effect = Exception("Broker unavailable")
        view = SMSOTPAuthViewSet.as_view({"post": "send"})
        request = self.factory.post(
            "/api/users/v1/auth/otp/sms/send/",
            {
                "phone_number": "+12025550123",
                "purpose": OTPPurposeChoices.LOGIN,
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_202_ACCEPTED
        mock_send_otp.assert_not_called()

    @patch("core.apps.users.api.serializers.base.get_verify_otp_service")
    def test_otp_verify_view_invalid_otp_returns_400(self, mock_get_verify_service):
        mock_get_verify_service.return_value.verify.return_value = OTPVerifyOutput(
            valid=False,
            identifier="+12025550123",
            message="Invalid OTP code.",
            remaining_attempts=4,
            is_locked=False,
        )

        view = SMSOTPAuthViewSet.as_view({"post": "login"})
        request = self.factory.post(
            "/api/users/v1/auth/otp/sms/login/",
            {
                "phone_number": "+12025550123",
                "otp_code": "000000",
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.django_db
    @patch("core.apps.users.api.views.get_jwt_tokens_for_user")
    @patch(
        "core.apps.users.api.views.SocialAuthServiceFactory.authenticate_or_register"
    )
    def test_google_login_view_success(self, mock_auth_or_reg, mock_jwt):
        mock_user = User(
            id="123e4567-e89b-12d3-a456-426614174000",
            username="google_user",
            email="g@example.com",
        )
        mock_auth_or_reg.return_value = (mock_user, False)
        mock_jwt.return_value = {"access": "access-xyz", "refresh": "refresh-xyz"}

        view = GoogleLoginView.as_view()
        request = self.factory.post(
            "/api/users/auth/social/google/",
            {"id_token": "valid-google-id-token"},
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.data

    def test_get_auth_redirect_url_safe_and_fallback(self):
        """get_auth_redirect_url returns safe relative or in-app url and rejects malicious external targets."""
        req_safe = self.factory.get("/api/v1/auth/login/?next=/orders/")
        assert get_auth_redirect_url(req_safe) == "/orders/"

        req_in_app_host = self.factory.get(
            "/api/v1/auth/login/?next=http://testserver/orders/"
        )
        assert get_auth_redirect_url(req_in_app_host) == "http://testserver/orders/"

        req_unsafe = self.factory.get(
            "/api/v1/auth/login/?next=https://attacker.com/evil"
        )
        assert get_auth_redirect_url(req_unsafe) == "/"

        req_proto_relative = self.factory.get(
            "/api/v1/auth/login/?next=//attacker.com/evil"
        )
        assert get_auth_redirect_url(req_proto_relative) == "/"

        req_payload = self.factory.post(
            "/api/v1/auth/login/",
            {"next": "/profile/"},
            format="json",
        )
        assert get_auth_redirect_url(req_payload) == "/profile/"

    @pytest.mark.django_db
    def test_login_view_trims_password_whitespace(self):
        """Password containing leading and trailing spaces is trimmed during login."""
        UserFactory(
            username="spaced_password_user",
            email="spaced@example.com",
            password="SecretPass123!",  # pragma: allowlist secret
            is_active=True,
        )

        view = PasswordAuthViewSet.as_view({"post": "login"})
        request = self.factory.post(
            "/api/users/v1/auth/password/login/",
            {
                "username": "spaced_password_user",
                "password": "  SecretPass123!  ",  # pragma: allowlist secret
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.data
        assert response.data["user"]["username"] == "spaced_password_user"

    @pytest.mark.django_db
    @patch("core.apps.users.api.serializers.base.get_verify_otp_service")
    def test_otp_verify_view_case_insensitive_email(self, mock_get_verify_service):
        """EmailOTPAuthViewSet matches registered email case-insensitively."""
        mock_get_verify_service.return_value.verify.return_value = OTPVerifyOutput(
            valid=True,
            identifier="john.doe@example.com",
            message="OTP verified",
        )
        user = UserFactory(
            username="mixed_case_user",
            email="john.doe@example.com",
            is_active=True,
        )

        view = EmailOTPAuthViewSet.as_view({"post": "login"})
        request = self.factory.post(
            "/api/users/v1/auth/otp/email/login/",
            {
                "email": "JOHN.DOE@EXAMPLE.COM",
                "otp_code": "123456",
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_200_OK
        assert "id" not in response.data["user"]
        assert "customer" in response.data["user"]
        assert response.data["user"]["username"] == user.username

    @pytest.mark.django_db
    def test_auth_login_validator_blocks_restricted_user_before_tokens(self):
        """AUTH_LOGIN_VALIDATOR raising PermissionDenied blocks login without tokens or session."""
        user = UserFactory(
            username="restricted_user",
            password="ValidPass123",  # pragma: allowlist secret
            is_staff=False,
        )

        view = PasswordAuthViewSet.as_view({"post": "login"})
        request = self.factory.post(
            "/api/users/v1/auth/password/login/",
            {
                "username": user.username,
                "password": "ValidPass123",  # pragma: allowlist secret
            },
            format="json",
        )
        with (
            override_settings(
                CORE_USERS_SETTINGS={
                    "AUTH_LOGIN_VALIDATOR": f"{__name__}._reject_non_staff"
                }
            ),
            patch("core.apps.users.api.views.login") as mock_login,
        ):
            response = view(request)

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert "access" not in response.data
        assert "refresh" not in response.data
        mock_login.assert_not_called()

    @pytest.mark.django_db
    @pytest.mark.parametrize("validator_path", ["", "   "])
    def test_auth_login_validator_empty_allows_login_without_import(
        self, validator_path
    ):
        """Empty AUTH_LOGIN_VALIDATOR skips import_string and permits login."""
        user = UserFactory(
            username="unrestricted_user",
            password="ValidPass123",  # pragma: allowlist secret
            is_staff=False,
        )
        view = PasswordAuthViewSet.as_view({"post": "login"})
        request = self.factory.post(
            "/api/users/v1/auth/password/login/",
            {
                "username": user.username,
                "password": "ValidPass123",  # pragma: allowlist secret
            },
            format="json",
        )
        with (
            override_settings(
                CORE_USERS_SETTINGS={"AUTH_LOGIN_VALIDATOR": validator_path}
            ),
            patch("core.apps.users.api.views.import_string") as mock_import_string,
        ):
            response = view(request)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["access"]
        assert response.data["refresh"]
        mock_import_string.assert_not_called()

    @pytest.mark.django_db
    def test_auth_redirect_resolver_routes_by_role_unless_next_given(self):
        """AUTH_REDIRECT_RESOLVER selects role-based redirect_url when next is omitted."""
        staff_user = UserFactory(
            username="staff_redirect_user",
            password="ValidPass123",  # pragma: allowlist secret
            is_staff=True,
        )
        view = PasswordAuthViewSet.as_view({"post": "login"})

        with override_settings(
            CORE_USERS_SETTINGS={
                "AUTH_REDIRECT_RESOLVER": f"{__name__}._role_redirect_resolver"
            }
        ):
            req_default = self.factory.post(
                "/api/users/v1/auth/password/login/",
                {
                    "username": staff_user.username,
                    "password": "ValidPass123",  # pragma: allowlist secret
                },
                format="json",
            )
            res_default = view(req_default)
            assert res_default.status_code == status.HTTP_200_OK
            assert res_default.data["redirect_url"] == "/admin/"

            req_next = self.factory.post(
                "/api/users/v1/auth/password/login/",
                {
                    "username": staff_user.username,
                    "password": "ValidPass123",  # pragma: allowlist secret
                    "next": "/custom/",
                },
                format="json",
            )
            res_next = view(req_next)
            assert res_next.status_code == status.HTTP_200_OK
            assert res_next.data["redirect_url"] == "/custom/"


def _reject_non_staff(request, user):
    if not user.is_staff:
        raise PermissionDenied("Role not permitted for web login.")


def _role_redirect_resolver(request, *, user=None, same_hosts_only=True):
    if _get_next_from_request(request):
        return get_auth_redirect_url(request, same_hosts_only=same_hosts_only)
    return "/admin/" if (user and user.is_staff) else "/portal/"
