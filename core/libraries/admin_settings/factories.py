"""
Provide factories for admin settings tests.
"""

import factory

from core.libraries.admin_settings import get_admin_settings_model

AdminSettings = get_admin_settings_model()


class AdminSettingsFactory(factory.django.DjangoModelFactory):
    """
    Create admin policy for a content type supplied by the caller.
    """

    class Meta:
        """
        Resolve the active swappable model for test records.
        """

        model = AdminSettings
