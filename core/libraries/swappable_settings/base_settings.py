"""
Metaclass and ``BaseSettings`` container for ``core.libraries.swappable_settings``.
"""

from __future__ import annotations

import inspect
import typing

from django.db.models import TextChoices

from core.libraries.swappable_settings.errors import AppSettingException
from core.libraries.swappable_settings.lazy_objects import (
    InterfaceTypeChoices,
    error_codes,
)
from core.libraries.swappable_settings.lazy_objects.error_codes import ErrorCodes
from core.libraries.swappable_settings.types.base import BaseDescriptor
from core.utils.file_handling import classes_from_file, load_file_from_package


class SettingsMeta(type):
    """
    Metaclass for ``BaseSettings`` collecting descriptors at class-definition time.
    """

    @staticmethod
    def build_descriptor_map(kls_attrs: dict) -> dict:
        """
        Build a mapping of ``{descriptor_name: descriptor}``.
        """
        return {
            attr_name: attr_val
            for attr_name, attr_val in kls_attrs.items()
            if isinstance(attr_val, BaseDescriptor)
        }

    def __new__(mcs, name, bases, attrs):
        """
        Validate ``SETTINGS_KEY`` and collect descriptors on subclasses.
        """
        from core.exceptions import InvalidTypeError  # noqa: PLC0415

        cls: type[BaseSettings] = super().__new__(mcs, name, bases, attrs)

        if name == "BaseSettings":
            cls._descriptors = {}
            return cls

        if not hasattr(cls, "SETTINGS_KEY"):
            raise AppSettingException("SETTINGS_KEY is required to define app_settings")

        settings_key = getattr(cls, "SETTINGS_KEY", None)
        if not isinstance(settings_key, str):
            raise InvalidTypeError(type=type(settings_key), expected=str)

        cls._descriptors = SettingsMeta.build_descriptor_map(attrs)
        return cls


class BaseSettings(metaclass=SettingsMeta):
    """
    Base class for all app settings classes.

    Subclasses automatically get ``_descriptors`` collection, startup validation,
    and autodiscovery of ``interface_types.py`` and ``error_codes.py``.
    """

    SETTINGS_KEY: str
    _descriptors: dict = {}

    INTERFACES_FILE_NAME = "interface_types"
    ERROR_CODES_FILE_NAME = "error_codes"

    @property
    def override_settings_name(self):
        """
        Return the Django settings key used for project-level overrides.
        """
        return self.SETTINGS_KEY

    def __init__(self):
        """
        Load app interface types & error codes, then validate and autodiscover descriptors.
        """
        self.load_error_codes()
        self.load_interface_types()

        for descriptor in self._descriptors.values():
            descriptor: BaseDescriptor
            descriptor.validate()
            descriptor.autodiscovery(self)

    @classmethod
    def load_interface_types(cls) -> None:
        """
        Load ``TextChoices`` subclasses from ``interface_types.py`` into ``InterfaceTypeChoices``.
        """
        file = load_file_from_package(cls.INTERFACES_FILE_NAME, target_class=cls)
        if not file:
            return

        for kls in classes_from_file(file):
            if (
                inspect.isclass(kls)
                and issubclass(kls, TextChoices)
                and kls is not TextChoices
            ):
                InterfaceTypeChoices.contribute(kls)

    @classmethod
    def load_error_codes(cls) -> None:
        """
        Load ``ErrorCodes`` subclasses from ``error_codes.py`` into ``error_codes``.
        """
        file = load_file_from_package(cls.ERROR_CODES_FILE_NAME, target_class=cls)
        if not file:
            return

        for kls in classes_from_file(file):
            if (
                inspect.isclass(kls)
                and issubclass(kls, ErrorCodes)
                and kls is not ErrorCodes
            ):
                error_codes.contribute(kls)

    def raw(self, setting_name: str) -> typing.Any:
        """
        Return the raw setting value from ``django.conf.settings`` or default.

        Args:
            setting_name (str): Descriptor attribute name.

        Returns:
            Any: Raw setting value.
        """
        descriptor: BaseDescriptor = self._descriptors.get(setting_name)
        if not descriptor:
            raise AttributeError(f"Setting '{setting_name}' not found")

        return descriptor.get_raw_value(self)

    @classmethod
    def get_descriptors(cls) -> dict:
        """
        Return all ``BaseDescriptor`` instances defined on this settings class.
        """
        return cls._descriptors

    @classmethod
    def get_setting_names(cls) -> list:
        """
        Return the names of all settings defined on this class.
        """
        return list(cls._descriptors.keys())
