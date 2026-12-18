"""
Reserve app-specific settings for later billing features.
"""

from core.libraries.swappable_settings import BaseSettings


class BillingSettings(BaseSettings):
    """
    Group billing settings under one host-configurable namespace.

    No app-specific descriptors are required by the models step.
    """

    SETTINGS_KEY = "CORE_BILLING_SETTINGS"
