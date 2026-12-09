"""
Constance descriptor for runtime-editable flags backed by ``django-constance``.
"""

from __future__ import annotations

import logging
import typing
from functools import cached_property

from constance import config
from django.conf import settings

from core.libraries.swappable_settings.errors import AppSettingException
from core.libraries.swappable_settings.types.base import BaseDescriptor

if typing.TYPE_CHECKING:
    from core.libraries.swappable_settings.base_settings import BaseSettings

CONSTANCE_CONFIG_ENTRY: typing.TypeAlias = tuple[typing.Any, str, type]

LOGGER = logging.getLogger(__name__)


class Constance(BaseDescriptor):
    """
    Constance are cached database flags provided by ``django-constance``.
    """

    @cached_property
    def constance_key(self) -> str:
        """
        Return the ``django-constance`` key for this descriptor (e.g. ``CORE_CRM_FLAG``).
        """
        if not hasattr(self, "name"):
            raise RuntimeError("Attribute `name` not found on descriptor")

        settings_key = getattr(self, "app_settings_key", None)
        if not settings_key:
            raise RuntimeError("Attribute `app_settings_key` not found on descriptor")

        prefix = settings_key.removesuffix("_SETTINGS")
        return f"{prefix}_{self.name}".upper()

    def _update_constance_configfieldsets(self) -> None:
        """
        Update ``CONSTANCE_CONFIG_FIELDSETS`` in Django settings.
        """
        fieldset_key = getattr(self, "app_settings_key")
        fieldsets = getattr(settings, "CONSTANCE_CONFIG_FIELDSETS", {})

        if not isinstance(fieldsets, dict):
            raise AppSettingException(
                "Malformed CONSTANCE_CONFIG_FIELDSETS", self.app_settings_key
            )

        fieldset_val = fieldsets.get(fieldset_key, None)

        if fieldset_val is None:
            fieldsets[fieldset_key] = {
                "fields": (self.constance_key,),
                "collapse": False,
            }

        elif (
            isinstance(fieldset_val, (list, tuple))
            and self.constance_key not in fieldset_val
        ):
            new_val = list(fieldset_val)
            new_val.append(self.constance_key)
            fieldsets[fieldset_key] = tuple(new_val)

        elif isinstance(fieldset_val, dict) and "fields" in fieldset_val:
            fields = fieldset_val["fields"]
            fieldset_val["collapse"] = True
            if isinstance(fields, (list, tuple)) and self.constance_key not in fields:
                fields_list = list(fields)
                fields_list.append(self.constance_key)
                fieldset_val["fields"] = tuple(fields_list)

        setattr(settings, "CONSTANCE_CONFIG_FIELDSETS", fieldsets)

    def _update_constance_config(self, config_entry: CONSTANCE_CONFIG_ENTRY) -> None:
        """
        Register this descriptor in ``settings.CONSTANCE_CONFIG``.
        """
        constance_config = getattr(settings, "CONSTANCE_CONFIG", {})
        constance_config[self.constance_key] = config_entry
        setattr(settings, "CONSTANCE_CONFIG", constance_config)

    def autodiscovery(self, instance: BaseSettings = None) -> None:
        """
        Register constance entry and fieldset in Django settings using ``get_raw_value``.
        """
        raw_value = self.get_raw_value(instance)
        config_entry: CONSTANCE_CONFIG_ENTRY = (
            raw_value,
            self.help_text,
            self.data_type,
        )
        self._update_constance_config(config_entry)
        self._update_constance_configfieldsets()

    def resolve(self, raw_value: typing.Any) -> typing.Any:
        """
        Retrieve live constance value from cache or database.
        """
        constance_value = None

        try:
            constance_value = getattr(config, self.constance_key)

        except RuntimeError as tempExp:
            raise AppSettingException(
                f"Invalid Descriptor: {str(tempExp)}", self.app_settings_key
            ) from tempExp

        except AttributeError as attrError:
            LOGGER.error(
                msg=f"Constance Not found for {self.constance_key}", exc_info=attrError
            )

        except Exception as e:
            raise AppSettingException(str(e), self.app_settings_key) from e

        return constance_value
