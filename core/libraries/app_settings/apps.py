"""
Django AppConfig for ``core.libraries.app_settings``.
"""

from django.apps import AppConfig


class AppSettingsConfig(AppConfig):
    """
    App configuration for the ``app_settings`` library app.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.libraries.app_settings"
    label = "app_settings"

    def ready(self):
        from core.libraries.app_settings.interface_types import (  # noqa: PLC0415
            AppSettingsInterfaceTypeChoices,
        )
        from core.libraries.app_settings.lazy_objects import (  # noqa: PLC0415
            InterfaceTypeChoices,
        )

        InterfaceTypeChoices.contribute(AppSettingsInterfaceTypeChoices)
