"""
Django AppConfig for ``core.libraries.seeder``.
"""

from django.apps import AppConfig


class SeederConfig(AppConfig):
    """
    App configuration for the ``seeder`` library app.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.libraries.seeder"
    label = "seeder"

    def ready(self) -> None:
        """
        Connect receivers that contribute the seeder admin page.
        """
        from core.libraries.seeder import admin  # noqa: F401, PLC0415
