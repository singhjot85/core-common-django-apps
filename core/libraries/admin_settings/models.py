"""
Provide the default swappable admin settings model.
"""

from core.libraries.admin_settings.models_abstract import AbstractAdminSettings


class AdminSettings(AbstractAdminSettings):
    """
    Store per-model admin settings for hosts using the core model.
    """

    class Meta(AbstractAdminSettings.Meta):
        """
        Allow hosts to replace the concrete admin settings model.
        """

        swappable = "ADMIN_SETTINGS_ADMIN_SETTINGS_MODEL"
