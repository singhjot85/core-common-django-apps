"""
Database-backed ``Configuration`` descriptor with JSON Schema validation.
"""

from __future__ import annotations

import logging
import typing

from django.core.exceptions import ValidationError as DjangoValidationError
from django_jsonform.validators import JSONSchemaValidator

from core.libraries.swappable_settings.errors import AppSettingException
from core.libraries.swappable_settings.types.base import BaseDescriptor

if typing.TYPE_CHECKING:
    from core.libraries.swappable_settings.base_settings import BaseSettings

LOGGER = logging.getLogger(__name__)


class Configuration(BaseDescriptor):
    """
    Configuration setting descriptor for database-backed versioned JSON payloads.

    Supports optional JSON Schema validation at startup via ``requires_validation``
    and ``schema`` using ``django-jsonform``.
    """

    def __init__(
        self,
        default: typing.Any,
        interface_type: str,
        data_type: typing.Union[type, list[type], tuple[type, ...]],
        help_text: str = "",
        requires_validation: bool = False,
        schema: dict[str, typing.Any] | None = None,
    ):
        """
        Initialize Configuration descriptor.

        Args:
            default (Any): Default JSON-compatible value.
            interface_type (str): Configuration interface key.
            data_type (type | list[type] | tuple[type, ...]): Expected Python type.
            help_text (str, optional): Human-readable description. Defaults to "".
            requires_validation (bool, optional): Validate against ``schema`` at startup.
                Defaults to False.
            schema (dict[str, Any] | None, optional): JSON Schema used when
                ``requires_validation`` is True. Defaults to None.

        Raises:
            AppSettingException:
            - ``requires_validation`` is True and ``schema`` is missing or not a non-empty dict.
        """
        if requires_validation and (not isinstance(schema, dict) or not schema):
            raise AppSettingException(
                "A non-empty dict 'schema' is required when requires_validation=True."
            )

        self.interface_type = interface_type
        self.requires_validation = requires_validation
        self.schema = schema
        super().__init__(default, data_type, help_text)

    def validate(self, value: typing.Any = None) -> None:
        """
        Validate type and, when ``requires_validation`` is True, validate against ``schema``.
        """
        super().validate(value)
        if not self.requires_validation:
            return

        target = self.default if value is None else value
        try:
            JSONSchemaValidator(schema=self.schema)(target)
        except DjangoValidationError as exc:
            raise AppSettingException(
                f"JSON schema validation failed: {exc.message}",
                getattr(self, "app_settings_key", None),
            ) from exc

    def autodiscovery(self, instance: BaseSettings = None) -> None:
        """
        Validate raw configuration value against ``schema`` and persist default in DB.
        """
        from core.libraries.swappable_settings import (  # noqa: PLC0415
            get_configuration_model,
        )

        raw_value = self.get_raw_value(instance)
        self.validate(raw_value)
        key = self.name.lower()

        try:
            ConfigurationModel = get_configuration_model()
            ConfigurationModel.set_config(
                interface_type=self.interface_type,
                details={key: raw_value},
                set_cache=False,
            )
        except Exception as e:
            LOGGER.warning(
                "Configuration autodiscovery skipped for %s (%s): %s",
                self.name,
                self.interface_type,
                e,
            )

    def resolve(self, raw_value: typing.Any) -> typing.Any:
        """
        Retrieve configuration value from cache or database.
        """
        from core.libraries.swappable_settings import (  # noqa: PLC0415
            get_configuration_model,
        )

        ConfigurationModel = get_configuration_model()

        try:
            config_details = ConfigurationModel.get_configuration(
                interface_type=self.interface_type
            )
            ConfigurationModel.validate_configuration(
                self.interface_type, config_details
            )
            return config_details.get(self.name.lower(), self.default)
        except Exception as e:
            raise AppSettingException(str(e), self.app_settings_key) from e
