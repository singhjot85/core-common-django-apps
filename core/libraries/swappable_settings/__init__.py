"""
Reusable application settings, dynamic choices, and declarative error codes library.
"""

import typing

from django.apps import apps as django_apps
from django.conf import settings

from core.libraries.swappable_settings.base_settings import BaseSettings
from core.libraries.swappable_settings.errors import (
    AppSettingException,
    CoreException,
    CoreValidationException,
    handle_core_exception,
)
from core.libraries.swappable_settings.lazy_objects import (
    BaseLazyRegistry,
    ErrorCodes,
    ErrorDefinition,
    InterfaceTypeChoices,
    LazyDynamicChoices,
    LazyErrorCodes,
    TupleEnum,
    error_codes,
    get_interface_type_choices,
)
from core.libraries.swappable_settings.types import (
    BaseDescriptor,
    Configuration,
    Constance,
    Settings,
    SettingsType,
)

if typing.TYPE_CHECKING:
    from core.libraries.swappable_settings.models_abstract import (
        AbstractConfiguration,
        AbstractConfigurationSchema,
    )


def get_configuration_model():
    """
    Return the active swappable ``Configuration`` model.
    """
    return typing.cast(
        type["AbstractConfiguration"],
        django_apps.get_model(
            settings.SWAPPABLE_SETTINGS_CONFIGURATION_MODEL, require_ready=False
        ),
    )


def get_configuration_schema_model():
    """
    Return the active swappable ``ConfigurationSchema`` model.
    """
    return typing.cast(
        type["AbstractConfigurationSchema"],
        django_apps.get_model(
            settings.SWAPPABLE_SETTINGS_CONFIGURATION_SCHEMA_MODEL, require_ready=False
        ),
    )


__all__ = [
    "AppSettingException",
    "BaseDescriptor",
    "BaseLazyRegistry",
    "BaseSettings",
    "Configuration",
    "Constance",
    "CoreException",
    "CoreValidationException",
    "ErrorCodes",
    "ErrorDefinition",
    "InterfaceTypeChoices",
    "LazyDynamicChoices",
    "LazyErrorCodes",
    "Settings",
    "SettingsType",
    "TupleEnum",
    "error_codes",
    "get_configuration_model",
    "get_configuration_schema_model",
    "get_interface_type_choices",
    "handle_core_exception",
]
