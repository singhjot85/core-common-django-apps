"""
Common base class for Django model admins across core applications.
"""

from django.contrib import admin
from django.db import models

from core.apps.security.admin_mixins import EncryptedFieldAdminMixin
from core.libraries.admin_settings.mixins import ReadOnlyMixin
from core.libraries.admin_settings.widgets import JSONWidget


class CoreAdminBase(EncryptedFieldAdminMixin, ReadOnlyMixin, admin.ModelAdmin):
    """
    Apply encrypted-field widgets, per-model admin settings, and default widgets.

    Composes:
    - ``EncryptedFieldAdminMixin``: automatic permission-gated decrypt/encrypt
      widgets for every ``EncryptedFieldMixin`` field declared on the model.
    - ``ReadOnlyMixin``: per-model access policy driven by ``admin_settings``.
    - ``JSONWidget`` default for plain ``models.JSONField`` columns.
    """

    formfield_overrides = {
        models.JSONField: {"widget": JSONWidget},
    }
