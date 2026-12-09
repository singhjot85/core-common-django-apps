"""
Singleton lazy registries for ``core.libraries.swappable_settings``.
"""

from core.libraries.swappable_settings.lazy_objects.base import BaseLazyRegistry
from core.libraries.swappable_settings.lazy_objects.error_codes import (
    ErrorCodes,
    ErrorDefinition,
    LazyErrorCodes,
)
from core.libraries.swappable_settings.lazy_objects.interface_types import (
    DynamicChoiceType,
    LazyDynamicChoices,
    TupleEnum,
)

InterfaceTypeChoices = LazyDynamicChoices()
error_codes = LazyErrorCodes()


def get_interface_type_choices() -> list[tuple]:
    """
    Return dynamic choices from ``InterfaceTypeChoices`` for Django model fields.
    """
    return InterfaceTypeChoices.choices


__all__ = [
    "BaseLazyRegistry",
    "DynamicChoiceType",
    "ErrorCodes",
    "ErrorDefinition",
    "InterfaceTypeChoices",
    "LazyDynamicChoices",
    "LazyErrorCodes",
    "TupleEnum",
    "error_codes",
    "get_interface_type_choices",
]
