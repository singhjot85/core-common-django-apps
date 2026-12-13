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
        from core.libraries.admin_settings.signals import (  # noqa: PLC0415
            admin_urls_ready,
        )
        from core.libraries.seeder import admin  # noqa: F401, PLC0415
        from core.libraries.seeder.recievers import (  # noqa: PLC0415
            register_fixture_management_urls,
        )

        admin_urls_ready.connect(
            register_fixture_management_urls,
            dispatch_uid="seeder.register_fixture_management_urls",
        )
