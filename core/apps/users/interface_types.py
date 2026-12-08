"""
Configuration interface types for ``core.apps.users``.
"""

from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _


class UsersInterfaceTypeChoices(TextChoices):
    """
    Interface types contributed by the Users app.
    """

    USERS_TEMPLATE_LABEL = "users_template_label", _("Users Template Label")
