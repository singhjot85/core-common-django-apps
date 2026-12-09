"""
Abstract base descriptor for ``core.libraries.swappable_settings``.
"""

from __future__ import annotations

import typing

from django.conf import settings

from core.libraries.swappable_settings.errors import AppSettingException

if typing.TYPE_CHECKING:
    from core.libraries.swappable_settings.base_settings import BaseSettings


class BaseDescriptor:
    """
    Abstract template-pattern descriptor for app settings.

    Subclasses implement ``resolve(raw_value)``. Override resolution
    (``settings.<SETTINGS_KEY>[name] -> default``) is shared here.
    """

    name: str
    app_settings_key: str

    def __init__(
        self,
        default: typing.Any,
        data_type: typing.Union[type, list[type], tuple[type, ...], str],
        help_text: str = "",
    ):
        """
        Initialize descriptor attributes and validate ``default``.

        Args:
            default (Any): Default value of the setting.
            data_type (type | list[type] | tuple[type, ...] | str): Expected type or ``SettingsType`` value.
            help_text (str, optional): Human-readable description. Defaults to "".
        """
        self.name: typing.Optional[str] = None
        self.app_settings_key: typing.Optional[str] = None
        self.default = default
        self.data_type = data_type
        self.help_text = help_text

        self.validate(self.default)

    def validate(self, value: typing.Any = None) -> None:
        """
        Validate that ``value`` (or ``self.default``) matches ``self.data_type``.
        """
        from core.exceptions import InvalidTypeError  # noqa: PLC0415

        if value is None:
            value = self.default

        if not isinstance(value, self.data_type):
            raise InvalidTypeError(type=type(value), expected=type(self.data_type))

    def __set_name__(self, owner: type[BaseSettings], name: str) -> None:
        """
        Bind descriptor attribute name and parent ``SETTINGS_KEY``.
        """
        self.name = name
        self.app_settings_key = getattr(owner, "SETTINGS_KEY")

    def __set__(self, instance: BaseSettings, value: typing.Any) -> None:
        """
        Prevent runtime mutation via attribute assignment.
        """
        raise AttributeError(
            f"{self.name!r} is read-only. Use project_settings."
            f"{instance.SETTINGS_KEY} or django.test.override_settings "
            f"to vary it, rather than assigning to it directly."
        )

    def __get__(self, instance: BaseSettings, owner: type) -> typing.Any:
        """
        Return the descriptor on class access or the resolved setting on instance access.
        """
        if instance is None:
            return self

        raw_value = self.get_raw_value(instance)
        value = self.resolve(raw_value)
        self.validate(value)

        return value

    def get_raw_value(self, instance: BaseSettings = None) -> typing.Any:
        """
        Return the raw value from ``django.conf.settings.<SETTINGS_KEY>`` or ``default``.

        Args:
            instance (BaseSettings, optional): Settings instance. Defaults to None.

        Returns:
            Any: Raw setting value.
        """
        settings_key = self.app_settings_key
        if not settings_key:
            raise AppSettingException(
                "Setting Key not defined", setting_label=self.name
            )

        overrides = getattr(settings, settings_key, {})
        if isinstance(overrides, dict):
            return overrides.get(self.name, self.default)

        return self.default

    def resolve(self, raw_value: typing.Any) -> typing.Any:
        """
        Per-type resolution hook implemented by subclasses.
        """
        raise NotImplementedError(
            f"resolve not implemented for setting descriptor: {self.__class__.__name__}"
        )

    def autodiscovery(self, instance: BaseSettings = None) -> None:
        """
        Optional startup registration hook run during ``BaseSettings.__init__``.
        """
