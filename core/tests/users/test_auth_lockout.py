"""
Tests for JWT Token Jitter, Auth Cookies, Auth Lockout, Session Revocation,
and Zero-Enumeration Authentication Responses.
"""

from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)
from rest_framework_simplejwt.tokens import RefreshToken

from core.apps.users.api.views import (
    AccountUnlockView,
    PasswordAuthViewSet,
    SMSOTPAuthViewSet,
    get_jwt_tokens_for_user,
)
from core.apps.users.factories import UserFactory
from core.apps.users.utils import (
    LOCKOUT_NAMESPACE,
    is_user_locked,
    lock_user_account,
    record_user_failed_attempt,
    unlock_user_account,
)
from core.config.middlewares.jwt_cookie_auth import (
    JWTCookieAuthenticationMiddleware,
)
from core.services.auth_lockout import AuthLockoutService
from core.services.otp import OTPVerifyOutput

User = get_user_model()


@pytest.fixture(autouse=True)
def clear_test_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
class TestJWTJitterAndCookies:
    def test_jwt_tokens_have_65_to_75_percent_jitter(self):
        user = UserFactory(
            username="jitter_user",
            email="jitter@test.com",
            password="TestPassword123!",  # pragma: allowlist secret
        )

        base_seconds = jwt_settings.ACCESS_TOKEN_LIFETIME.total_seconds()
        min_expected = int(base_seconds * 0.65)
        max_expected = int(base_seconds * 0.75) + 2

        for _ in range(10):
            tokens = get_jwt_tokens_for_user(user)
            assert "access" in tokens
            assert "refresh" in tokens
            assert "access_expires_in" in tokens
            assert min_expected <= tokens["access_expires_in"] <= max_expected

    def test_set_auth_cookies_sets_expected_cookies(self):
        tokens = {
            "access": "mock-access-token",
            "refresh": "mock-refresh-token",
            "access_expires_in": 1800,
        }
        response = Response({"success": True})
        JWTCookieAuthenticationMiddleware.set_auth_cookies(response, tokens)

        assert "access_token" in response.cookies
        assert response.cookies["access_token"].value == "mock-access-token"
        assert response.cookies["access_token"]["samesite"] == "Lax"

        assert "refresh_token" in response.cookies
        assert response.cookies["refresh_token"].value == "mock-refresh-token"
        assert response.cookies["refresh_token"]["httponly"] is True


class TestAuthLockoutServiceIntegration:
    def test_record_failed_attempts_decrements_remaining(self):
        identifier = "user@tenant.io"
        remaining, is_locked = record_user_failed_attempt(identifier)
        assert remaining == 4
        assert is_locked is False

        remaining, is_locked = record_user_failed_attempt(identifier)
        assert remaining == 3
        assert is_locked is False

    @pytest.mark.django_db
    @patch("core.apps.users.utils.queue_task")
    def test_lockout_on_exhausting_attempts(self, mock_queue_task):
        identifier = "target_user"
        for _ in range(4):
            remaining, is_locked = record_user_failed_attempt(identifier)
            assert is_locked is False

        remaining, is_locked = record_user_failed_attempt(identifier)
        assert remaining == 0
        assert is_locked is True
        assert is_user_locked(identifier) is True

    @pytest.mark.django_db
    def test_lock_user_account_deactivates_and_revokes_sessions_and_tokens(self):
        """lock_user_account sets is_active=False, deletes Django sessions, and blacklists JWT refresh tokens."""
        user = UserFactory(
            username="revoked_user",
            email="revoked@test.com",
            password="TestPassword123!",  # pragma: allowlist secret
            is_active=True,
        )
        session = SessionStore()
        session["_auth_user_id"] = str(user.pk)
        session.save()

        RefreshToken.for_user(user)
        assert Session.objects.filter(session_key=session.session_key).exists()
        assert OutstandingToken.objects.filter(user=user).exists()

        meta = lock_user_account(
            identifier=user.email,
            unlock_token="tok-123",
            reference_id="ref-123",
        )

        user.refresh_from_db()
        assert user.is_active is False
        assert meta == {"user_id": str(user.pk), "recipient_email": user.email}
        assert not Session.objects.filter(session_key=session.session_key).exists()
        token_ids = list(
            OutstandingToken.objects.filter(user=user).values_list("id", flat=True)
        )
        assert BlacklistedToken.objects.filter(token_id__in=token_ids).count() == len(
            token_ids
        )

    @pytest.mark.django_db
    def test_verify_and_unlock_account_reactivates_user(self):
        user = UserFactory(
            username="locked_user",
            email="locked@test.com",
            password="TestPassword123!",  # pragma: allowlist secret
            is_active=False,
        )
        token = "valid-unlock-token-xyz"
        cache.set(
            AuthLockoutService.cache_key(
                token, namespace=LOCKOUT_NAMESPACE, suffix="unlock_token"
            ),
            {"identifier": user.email, "reference_id": "ref-unlock-1"},
            timeout=3600,
        )

        success, msg = unlock_user_account(token)
        assert success is True
        assert "unlocked" in msg.lower()

        user.refresh_from_db()
        assert user.is_active is True

    def test_verify_and_unlock_invalid_or_expired_token(self):
        success, msg = unlock_user_account("invalid-token")
        assert success is False
        assert "invalid" in msg.lower() or "expired" in msg.lower()


@pytest.mark.django_db
class TestZeroEnumerationAuthentication:
    def test_password_login_invalid_credentials_returns_generic_error(self):
        factory = APIRequestFactory()
        view = PasswordAuthViewSet.as_view({"post": "login"})
        request = factory.post(
            "/api/users/v1/auth/password/login/",
            {
                "username": "non_existing_user",
                "password": "WrongPassword123!",  # pragma: allowlist secret
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert (
            response.data["detail"] == "Username or password combination is incorrect."
        )
        assert response.data["remaining_attempts"] == 4
        assert response.data["is_locked"] is False

    def test_password_login_lockout_after_max_attempts(self):
        factory = APIRequestFactory()
        view = PasswordAuthViewSet.as_view({"post": "login"})
        username = "attacked_account"
        for _ in range(4):
            req = factory.post(
                "/api/users/v1/auth/password/login/",
                {"username": username, "password": "Bad"},  # pragma: allowlist secret
                format="json",
            )
            res = view(req)
            assert res.status_code == status.HTTP_400_BAD_REQUEST

        req = factory.post(
            "/api/users/v1/auth/password/login/",
            {"username": username, "password": "Bad"},  # pragma: allowlist secret
            format="json",
        )
        res = view(req)
        assert res.status_code == status.HTTP_423_LOCKED
        assert "Account locked" in res.data["detail"]
        assert res.data["remaining_attempts"] == 0
        assert res.data["is_locked"] is True

    @patch("core.apps.users.api.serializers.base.get_verify_otp_service")
    def test_otp_verify_invalid_code_returns_generic_error_and_remaining(
        self, mock_get_verify_service
    ):
        mock_get_verify_service.return_value.verify.return_value = OTPVerifyOutput(
            valid=False,
            identifier="+12025550123",
            message="Code is invalid",
            remaining_attempts=4,
            is_locked=False,
        )

        factory = APIRequestFactory()
        view = SMSOTPAuthViewSet.as_view({"post": "login"})
        request = factory.post(
            "/api/users/v1/auth/otp/sms/login/",
            {
                "phone_number": "+12025550123",
                "otp_code": "999999",
            },
            format="json",
        )
        response = view(request)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "Attempts left: 4" in str(response.data["otp_code"])
        assert is_user_locked("+12025550123") is False

    def test_account_unlock_api_view_endpoint(self):
        factory = APIRequestFactory()
        view = AccountUnlockView.as_view()
        request = factory.get("/api/users/v1/auth/unlock/?token=fake-token")
        response = view(request)
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert response.data["unlocked"] is False
