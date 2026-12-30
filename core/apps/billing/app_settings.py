"""
App-specific settings for the billing application.
"""

from core.libraries.swappable_settings import BaseSettings, Settings


class BillingSettings(BaseSettings):
    """
    Group billing settings under one host-configurable namespace.
    """

    SETTINGS_KEY = "CORE_BILLING_SETTINGS"

    TEMPLATES_DIR: str = Settings(
        default="",
        data_type=str,
        help_text=(
            "Optional override directory for default billing template files. "
            "When empty, defaults to CORE_APP_DIR/billing/templates_default."
        ),
    )
    RENDER_TIMEOUT_SECONDS: int = Settings(
        default=15,
        data_type=int,
        help_text="Hard time limit in seconds for WeasyPrint PDF rendering.",
    )
