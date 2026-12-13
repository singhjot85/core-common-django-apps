"""
Provide the common base for Django model admins.
"""

from django.contrib import admin

from core.libraries.admin_settings.mixins import ReadOnlyMixin


class CoreAdminBase(ReadOnlyMixin, admin.ModelAdmin):
    """
    Apply per-model admin settings to a standard Django ModelAdmin.
    """
