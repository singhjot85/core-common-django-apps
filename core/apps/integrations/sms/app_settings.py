"""
Settings descriptor container for SMS integration defaults and backend drivers.
"""

from core.libraries.swappable_settings import BaseSettings, Settings, SettingsType


class IntegrationsSMSSettings(BaseSettings):
    """
    Settings descriptor container for SMS integration defaults and backend drivers.
    """

    SETTINGS_KEY = "CORE_INTEGRATIONS_SMS_SETTINGS"

    BACKEND = Settings(
        default="core.services.sms.backends.console.ConsoleSMSBackend",
        data_type=SettingsType.IMPORT.value,
        help_text="SMS delivery backend adapter class.",
    )
