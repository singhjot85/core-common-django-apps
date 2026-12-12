"""
Provide the default swappable admin settings model.
"""

from .models_abstract import AbstractAdminSettings


class AdminSettings(AbstractAdminSettings):
    """
    Store per-model admin settings for hosts using the core model.
    """

    class Meta(AbstractAdminSettings.Meta):
        swappable = "ADMIN_SETTINGS_ADMIN_SETTINGS_MODEL"
