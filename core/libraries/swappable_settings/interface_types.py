"""
Default configuration interface types for ``core.libraries.swappable_settings``.
"""

from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _


class AppSettingsInterfaceTypeChoices(TextChoices):
    """
    Default UI configuration interface type shipped with ``app_settings``.
    """

    UI_CONFIGURATION = "ui_configuration", _("UI Configuration")
