"""
Django AppConfig for ``core.libraries.swappable_settings``.
"""

from django.apps import AppConfig


class SwappableSettingsConfig(AppConfig):
    """
    App configuration for the ``app_settings`` library app.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.libraries.swappable_settings"
    label = "swappable_settings"

    def ready(self):
        from core.libraries.swappable_settings.interface_types import (  # noqa: PLC0415
            AppSettingsInterfaceTypeChoices,
        )
        from core.libraries.swappable_settings.lazy_objects import (  # noqa: PLC0415
            InterfaceTypeChoices,
        )

        InterfaceTypeChoices.contribute(AppSettingsInterfaceTypeChoices)
