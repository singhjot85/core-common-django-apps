"""
Static code-level ``Settings`` descriptor and ``SettingsType`` enum.
"""

import typing
from enum import Enum

from django.apps import apps
from django.db import models
from django.utils.module_loading import import_string

from core.libraries.swappable_settings.errors import AppSettingException
from core.libraries.swappable_settings.types.base import BaseDescriptor


class SettingsType(Enum):
    """
    Classification of static import and model reference setting descriptors.
    """

    IMPORT = "import"
    DEFERRED_IMPORT = "deferred_import"
    SINGLETON_IMPORT = "singleton_import"
    MODEL_IMPORT = "model_import"


_UNSET = object()
_IMPORT_TYPES = (
    SettingsType.IMPORT.value,
    SettingsType.DEFERRED_IMPORT.value,
    SettingsType.SINGLETON_IMPORT.value,
)


class Settings(BaseDescriptor):
    """
    Static code-level settings resolved from Django settings or defaults.

    Supports primitive flags, lazily imported classes/callables (``IMPORT``,
    ``DEFERRED_IMPORT``), lazily instantiated singletons (``SINGLETON_IMPORT``),
    and swappable Django model references (``MODEL_IMPORT``).
    """

    def __init__(
        self,
        default: typing.Any,
        data_type: typing.Union[type, list[type], tuple[type, ...], str],
        help_text: str = "",
    ):
        """
        Initialize setting descriptor and per-class singleton cache.
        """
        self._singleton_instances: dict[typing.Any, typing.Any] = {}
        super().__init__(default=default, data_type=data_type, help_text=help_text)

    def validate(self, value=_UNSET):
        """
        Validate setting value against ``self.data_type``.

        - Concrete types/tuples require ``isinstance(value, self.data_type)``.
        - ``None`` is permitted only for ``IMPORT``, ``DEFERRED_IMPORT``, and
          ``SINGLETON_IMPORT`` descriptors.
        - ``MODEL_IMPORT`` validates model labels via
          ``apps.get_model(value, require_ready=False)`` and resolved ``Model`` classes.
        - ``IMPORT`` variants validate dotted Python identifier syntax without
          eagerly importing modules so Django startup and migrations stay safe.
        """
        if value is _UNSET:
            value = self.default

        if isinstance(self.data_type, (type, tuple)):
            if not isinstance(value, self.data_type):
                from core.exceptions import InvalidTypeError  # noqa: PLC0415

                raise InvalidTypeError(type=type(value), expected=self.data_type)
            return

        if self.data_type == SettingsType.MODEL_IMPORT.value:
            if isinstance(value, str):
                try:
                    apps.get_model(value, require_ready=False)
                except Exception as e:
                    raise AppSettingException(
                        str(e), getattr(self, "app_settings_key", None)
                    ) from e
                return
            if not (isinstance(value, type) and issubclass(value, models.Model)):
                from core.exceptions import InvalidTypeError  # noqa: PLC0415

                raise InvalidTypeError(type=type(value), expected=models.Model)
            return

        if self.data_type in _IMPORT_TYPES:
            if value is None:
                return
            if isinstance(value, str):
                if (
                    not value.strip()
                    or "." not in value
                    or not all(part.isidentifier() for part in value.split("."))
                ):
                    raise AppSettingException(
                        f"Invalid dotted import path: {value!r}",
                        getattr(self, "app_settings_key", None),
                    )
                return
            if isinstance(value, (bool, int, float, list, dict, set, tuple)):
                from core.exceptions import InvalidTypeError  # noqa: PLC0415

                raise InvalidTypeError(type=type(value), expected=str)
            return

        raise AppSettingException(
            f"Invalid Settings type: {self.data_type}",
            getattr(self, "app_settings_key", None),
        )

    def resolve(self, raw_value):
        """
        Resolve setting value into a model class, imported class, or singleton instance.
        """
        if self.data_type == SettingsType.MODEL_IMPORT.value:
            return apps.get_model(raw_value, require_ready=True)

        if self.data_type in (
            SettingsType.IMPORT.value,
            SettingsType.DEFERRED_IMPORT.value,
        ):
            if isinstance(raw_value, str):
                return import_string(raw_value)
            return raw_value

        if self.data_type == SettingsType.SINGLETON_IMPORT.value:
            target = (
                import_string(raw_value) if isinstance(raw_value, str) else raw_value
            )
            if isinstance(target, type):
                if target not in self._singleton_instances:
                    self._singleton_instances[target] = target()
                return self._singleton_instances[target]
            return target

        return raw_value
