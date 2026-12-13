"""
Resolve the model that stores per-model admin settings.
"""

from typing import TYPE_CHECKING, cast

from django.apps import apps as django_apps
from django.conf import settings

if TYPE_CHECKING:
    from core.libraries.admin_settings.models_abstract import AbstractAdminSettings


def get_admin_settings_model() -> type["AbstractAdminSettings"]:
    """
    Return the active swappable admin settings model.
    """
    return cast(
        type["AbstractAdminSettings"],
        django_apps.get_model(
            settings.ADMIN_SETTINGS_ADMIN_SETTINGS_MODEL, require_ready=False
        ),
    )
