import typing

from core.libraries.swappable_settings import (
    BaseSettings,
    Constance,
    Settings,
    SettingsType,
)

if typing.TYPE_CHECKING:
    from core.apps.crm.adapters import UserCustomerAdapter
    from core.apps.users.api.serializers import (
        PasswordSignupSerializer,
        UserDetailsSerializer,
    )


class UsersSettings(BaseSettings):
    """
    App settings and runtime configuration for Users application.
    """

    SETTINGS_KEY = "CORE_USERS_SETTINGS"

    CUSTOMER_ADAPTER: type["UserCustomerAdapter"] | None = Settings(
        default="core.apps.crm.adapters.UserCustomerAdapter",
        data_type=SettingsType.IMPORT.value,
        help_text="Adapter class used to create and retrieve CRM customer records for users.",
    )

    # Serializer Bindings
    USER_DETAILS_SERIALIZER: type["UserDetailsSerializer"] = Settings(
        default="core.apps.users.api.serializers.UserDetailsSerializer",
        data_type=SettingsType.IMPORT.value,
        help_text="Serializer class for serializing authenticated user details.",
    )
    SIGNUP_SERIALIZER: type["PasswordSignupSerializer"] = Settings(
        default="core.apps.users.api.serializers.PasswordSignupSerializer",
        data_type=SettingsType.IMPORT.value,
        help_text="Serializer class for user signup / registration.",
    )

    # Services & Strategies
    USERNAME_GENERATOR = Settings(
        default="core.utils.generators.username.generate_unique_username",
        data_type=SettingsType.IMPORT.value,
        help_text="Callable to generate unique usernames when omitted during signup.",
    )
    AUTH_LOGIN_VALIDATOR = Settings(
        default="",
        data_type=str,
        help_text=(
            "Optional dotted import path to callable(request, user) invoked before "
            "session/token creation to gate logins. Empty string disables validation."
        ),
    )
    AUTH_REDIRECT_RESOLVER = Settings(
        default="core.utils.views.template.get_auth_redirect_url",
        data_type=SettingsType.IMPORT.value,
        help_text="Callable(request, *, user=None, same_hosts_only=True) resolving post-auth redirect URLs.",
    )

    # Runtime Feature Toggles (Constance)
    ENABLE_PASSWORD_LOGIN = Constance(
        default=True,
        help_text="Enable username/password login endpoint.",
        data_type=bool,
    )
    ENABLE_OTP_LOGIN = Constance(
        default=True,
        help_text="Enable phone and email OTP login flows.",
        data_type=bool,
    )
    ENABLE_SOCIAL_LOGIN = Constance(
        default=True,
        help_text="Enable Google and other social logins.",
        data_type=bool,
    )
    ALLOW_AUTO_REGISTRATION_ON_OTP = Constance(
        default=True,
        help_text="Automatically create accounts for unknown numbers on OTP verify.",
        data_type=bool,
    )
    OTP_EXPIRY_SECONDS = Constance(
        default=300,
        help_text="Time-to-live (in seconds) for OTP codes in cache.",
        data_type=int,
    )
    OTP_MAX_ATTEMPTS = Constance(
        default=5,
        help_text="Maximum failed verification attempts allowed per OTP session.",
        data_type=int,
    )

    # Settings
    OTP_LENGTH = Settings(
        default=6,
        data_type=int,
        help_text="Number of digits for generated numeric OTP codes.",
    )
    SYSTEM_USER_USERNAME = Settings(
        default="system",
        data_type=str,
        help_text="Username for the internal system user used for auditing and system operations.",
    )
    LOCKOUT_TOKEN_TIMEOUT = Settings(
        default=86400,  # 24 hours
        data_type=int,
        help_text="Validity for lockout token timeout.",
    )
    ONLY_ALLOW_IN_APP_REDIRECTS = Settings(
        default=True,
        data_type=bool,
        help_text="Enforce that post-authentication redirects only target in-app endpoints.",
    )
    OTP_EMAIL_SEND_TEMPLATE_KEY = Settings(
        default="otp_send",
        data_type=str,
        help_text="Communications email template interface_type used when sending OTP codes.",
    )
    OTP_SMS_SEND_TEMPLATE_KEY = Settings(
        default="otp_send",
        data_type=str,
        help_text="Communications SMS template interface_type used when sending OTP codes.",
    )
    ACCOUNT_UNLOCK_EMAIL_TEMPLATE_KEY = Settings(
        default="account_unlock",
        data_type=str,
        help_text="Communications email template interface_type used for account unlock links.",
    )
