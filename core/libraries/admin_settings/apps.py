"""
Configure the reusable admin settings app.
"""

from django.apps import AppConfig


class AdminSettingsConfig(AppConfig):
    """
    Register the app that owns per-model admin settings.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.libraries.admin_settings"
    label = "admin_settings"
    verbose_name = "Admin Settings"

    def ready(self):
        """
        Import the library shipped quick actions, so they load in registry
        """
