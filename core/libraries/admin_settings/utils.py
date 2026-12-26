"""
Provide the common base for Django model admins.
"""

from django.contrib import admin
from django.db import models

from core.libraries.admin_settings.mixins import ReadOnlyMixin
from core.libraries.admin_settings.widgets import JSONWidget


class CoreAdminBase(ReadOnlyMixin, admin.ModelAdmin):
    """
    Apply per-model admin settings and default widgets to a Django ModelAdmin.

    Uses ``JSONWidget`` by default for ``models.JSONField`` fields so every
    subclass gets a scrollable JSON editor with Format and Wrap/Unwrap buttons.
    """

    formfield_overrides = {
        models.JSONField: {"widget": JSONWidget},
    }
