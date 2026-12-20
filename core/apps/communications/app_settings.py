from core.libraries.swappable_settings import BaseSettings, Settings, SettingsType


class CommunicationsSettings(BaseSettings):
    """Email and SMS delivery defaults."""

    SETTINGS_KEY = "CORE_COMMUNICATIONS_SETTINGS"

    EMAIL_BACKEND = Settings(
        default="core.services.email.backends.console.CoreConsoleEmailBackend",
        data_type=SettingsType.IMPORT.value,
        help_text="Email delivery backend class.",
    )
    SMS_BACKEND = Settings(
        default="core.services.sms.backends.console.ConsoleSMSBackend",
        data_type=SettingsType.IMPORT.value,
        help_text="SMS delivery backend class.",
    )
    DEFAULT_FROM_EMAIL = Settings(
        default="noreply@example.com",
        data_type=str,
        help_text="Default sender email address.",
    )
