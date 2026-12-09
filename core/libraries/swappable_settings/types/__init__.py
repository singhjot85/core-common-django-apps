"""
Setting descriptor types for ``core.libraries.swappable_settings``.
"""

from core.libraries.swappable_settings.types.base import BaseDescriptor
from core.libraries.swappable_settings.types.configurations import Configuration
from core.libraries.swappable_settings.types.constance import Constance
from core.libraries.swappable_settings.types.settings import Settings, SettingsType

__all__ = [
    "BaseDescriptor",
    "Configuration",
    "Constance",
    "Settings",
    "SettingsType",
]
