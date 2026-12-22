"""End-to-end authentication flows (password, JWT lifecycle, email OTP, lockout)."""

import pytest
from django.core.cache import cache

from core.apps.communications.fixtures.seeder import EmailTemplateFixtureSeeder
from core.apps.users.factories import UserFactory
from core.tests.e2e import steps


@pytest.fixture(autouse=True)
def _clear_lockout_cache():
    """Clear LocMemCache before and after each auth flow test."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def _seed_auth_email_templates(db, settings):
    """Ensure production auth email templates and FRONTEND_URL exist for OTP/unlock flows."""
    EmailTemplateFixtureSeeder().run()
    settings.FRONTEND_URL = "https://app.example.test"


@pytest.mark.e2e
@pytest.mark.django_db
class TestPasswordAuthFlow:
    def test_signup_login_me_refresh_and_logout(self, tenant_client):
        """User signs up, fetches profile, logs in, refreshes token, and logs out."""
        password = "E2eUserPass123"  # pragma: allowlist secret
        signup_data = steps.password_signup(
            tenant_client,
            username="e2e_pw_user",
            password=password,
            first_name="E2E",
            email="e2e_pw@example.test",
        )
        assert signup_data["user"]["username"] == "e2e_pw_user"
        assert signup_data["access"]
        assert signup_data["refresh"]

        me_data = steps.get_current_user(
            tenant_client, access_token=signup_data["access"]
        )
        assert me_data["username"] == "e2e_pw_user"

        login_data = steps.password_login(
            tenant_client, username="e2e_pw_user", password=password
        )
        assert login_data["access"]
        assert login_data["refresh"]

        refreshed = steps.refresh_access_token(
            tenant_client, refresh=login_data["refresh"]
        )
        assert refreshed["access"]
        active_refresh = refreshed.get("refresh", login_data["refresh"])

        steps.logout_with_refresh_token(tenant_client, refresh=active_refresh)
        steps.refresh_access_token(
            tenant_client, refresh=active_refresh, expected_status=401
        )


@pytest.mark.e2e
@pytest.mark.django_db
class TestEmailOTPAndLockoutFlow:
    def test_email_otp_send_and_login(self, tenant_client, run_on_commit, mailoutbox):
        """Sending an email OTP delivers a code via mailoutbox that logs the user in."""
        user = UserFactory(email="otp_e2e@example.test")

        with run_on_commit():
            steps.send_email_otp(tenant_client, email=user.email, purpose="login")

        assert len(mailoutbox) == 1
        otp_code = steps.extract_otp_from_email(mailoutbox[0])

        login_data = steps.login_with_email_otp(
            tenant_client, email=user.email, otp_code=otp_code
        )
        assert login_data["access"]
        assert login_data["user"]["email"] == user.email

        me_data = steps.get_current_user(
            tenant_client, access_token=login_data["access"]
        )
        assert me_data["email"] == user.email

    def test_lockout_after_failed_attempts_and_unlock_via_email(
        self, tenant_client, run_on_commit, mailoutbox
    ):
        """Repeated failed logins lock the account, email an unlock token, and unlock restores login."""
        valid_password = "ValidLockPass123"  # pragma: allowlist secret
        wrong_password = "WrongLockPass123"  # pragma: allowlist secret
        user = UserFactory(
            username="e2e_lock_user",
            email="e2e_lock@example.test",
            password=valid_password,
        )

        for _ in range(4):
            fail_data = steps.password_login(
                tenant_client,
                username=user.username,
                password=wrong_password,
                expected_status=400,
            )
            assert fail_data["is_locked"] is False

        with run_on_commit():
            locked_data = steps.password_login(
                tenant_client,
                username=user.username,
                password=wrong_password,
                expected_status=423,
            )
        assert locked_data["is_locked"] is True
        assert locked_data["remaining_attempts"] == 0
        assert len(mailoutbox) == 1

        token = steps.extract_unlock_token_from_email(mailoutbox[0])
        unlock_data = steps.unlock_account(tenant_client, token=token)
        assert unlock_data["unlocked"] is True

        login_data = steps.password_login(
            tenant_client, username=user.username, password=valid_password
        )
        assert login_data["access"]
