"""
Django AppConfig for ``core.libraries.rules_engine``.
"""

from __future__ import annotations

from django.apps import AppConfig


class RulesEngineConfig(AppConfig):
    """
    App configuration bootstrapping the rules engine registries on startup.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.libraries.rules_engine"
    label = "rules_engine"
    verbose_name = "Rules Engine"

    def ready(self) -> None:
        """
        Idempotently bootstrap default core component registries at startup.
        """
        from core.libraries.rules_engine.registrations import (  # noqa: PLC0415
            bootstrap_default_registries,
        )

        bootstrap_default_registries()
