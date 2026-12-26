import pytest
from django.test import override_settings

from core.apps.users import app_settings
from core.apps.users.api.serializers import (
    PasswordSignupSerializer,
    UserDetailsSerializer,
)
from core.apps.users.app_settings import UsersSettings
from core.utils.generators.username import generate_unique_username
from core.utils.views.template import get_auth_redirect_url


class TestUsersAppSettings:
    """Tests verifying app_settings configuration and dynamic descriptors."""

    def test_settings_key(self):
        """Settings key should match CORE_USERS_SETTINGS."""
        assert app_settings.SETTINGS_KEY == "CORE_USERS_SETTINGS"

    def test_serializer_resolutions(self):
        """Serializers should resolve to declared classes."""
        assert app_settings.USER_DETAILS_SERIALIZER == UserDetailsSerializer
        assert app_settings.SIGNUP_SERIALIZER == PasswordSignupSerializer

    def test_template_key_defaults(self):
        """OTP and unlock template keys have production fixture defaults."""
        assert UsersSettings.OTP_EMAIL_SEND_TEMPLATE_KEY.default == "otp_send"
        assert UsersSettings.OTP_SMS_SEND_TEMPLATE_KEY.default == "otp_send"
        assert (
            UsersSettings.ACCOUNT_UNLOCK_EMAIL_TEMPLATE_KEY.default == "account_unlock"
        )

    def test_username_generator_resolution(self):
        """USERNAME_GENERATOR should resolve to generate_unique_username callable."""
        assert app_settings.USERNAME_GENERATOR == generate_unique_username

    @pytest.mark.parametrize("empty_value", ["", "   "])
    def test_auth_login_validator_accepts_empty_string(self, empty_value):
        """AUTH_LOGIN_VALIDATOR is a str setting and accepts empty/whitespace without importing."""
        with override_settings(
            CORE_USERS_SETTINGS={"AUTH_LOGIN_VALIDATOR": empty_value}
        ):
            assert app_settings.AUTH_LOGIN_VALIDATOR == empty_value

    def test_default_descriptor_defaults(self):
        """Check raw default values on descriptors without hitting live cache."""
        assert UsersSettings.ENABLE_PASSWORD_LOGIN.default is True
        assert UsersSettings.ENABLE_OTP_LOGIN.default is True
        assert UsersSettings.ENABLE_SOCIAL_LOGIN.default is True
        assert UsersSettings.ALLOW_AUTO_REGISTRATION_ON_OTP.default is True
        assert UsersSettings.OTP_EXPIRY_SECONDS.default == 300
        assert UsersSettings.OTP_MAX_ATTEMPTS.default == 5
        assert UsersSettings.OTP_LENGTH.default == 6
        assert UsersSettings.SYSTEM_USER_USERNAME.default == "system"
        assert UsersSettings.AUTH_LOGIN_VALIDATOR.default == ""
        assert UsersSettings.AUTH_LOGIN_VALIDATOR.data_type is str
        assert app_settings.AUTH_REDIRECT_RESOLVER == get_auth_redirect_url
