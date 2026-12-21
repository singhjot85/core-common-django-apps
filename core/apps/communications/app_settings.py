from core.libraries.swappable_settings import BaseSettings, Settings


class CommunicationsSettings(BaseSettings):
    """Email and SMS delivery defaults."""

    SETTINGS_KEY = "CORE_COMMUNICATIONS_SETTINGS"

    EMAIL_BACKEND = Settings(
        default="core.services.email.backends.console.CoreConsoleEmailBackend",
        data_type=str,
        help_text="Email delivery backend class.",
    )
    SMS_BACKEND = Settings(
        default="core.services.sms.backends.console.ConsoleSMSBackend",
        data_type=str,
        help_text="SMS delivery backend class.",
    )
    EMAIL_INTEGRATION = Settings(
        default=None,
        data_type=(str, type(None)),
        help_text="Provider integration key for email in the active tenant schema.",
    )
    SMS_INTEGRATION = Settings(
        default=None,
        data_type=(str, type(None)),
        help_text="Provider integration key for SMS in the active tenant schema.",
    )
    DEFAULT_FROM_EMAIL = Settings(
        default="noreply@example.com",
        data_type=str,
        help_text="Default sender email address.",
    )
    DEFAULT_FROM_NUMBER = Settings(
        default="", data_type=str, help_text="Default sender phone number"
    )
