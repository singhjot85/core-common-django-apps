"""
Core security application framework and dynamic model getters.
"""

import typing

from django.apps import apps as django_apps
from django.conf import settings

from core.apps.security.app_settings import SecuritySettings

if typing.TYPE_CHECKING:
    from core.apps.security.models_abstract import AbstractSecurityKey


app_settings: SecuritySettings = SecuritySettings()


def get_security_key_model() -> type["AbstractSecurityKey"]:
    """
    Return the configured concrete SecurityKey model class.
    """
    return typing.cast(
        type["AbstractSecurityKey"],
        django_apps.get_model(
            settings.SECURITY_SECURITY_KEY_MODEL, require_ready=False
        ),
    )


__all__ = [
    "app_settings",
    "get_security_key_model",
]
