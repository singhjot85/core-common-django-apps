"""
App settings and runtime configuration for Tenants application.
"""

from core.libraries.swappable_settings import BaseSettings, Settings


class TenantsSettings(BaseSettings):
    """
    App settings and runtime configuration for Tenants application.
    """

    SETTINGS_KEY = "CORE_TENANTS_SETTINGS"

    SEED_FIXTURES_ON_PROVISION: bool = Settings(
        default=True,
        data_type=bool,
        help_text=(
            "Automatically run tenant-scoped production fixtures after provisioning "
            "a new tenant schema."
        ),
    )
