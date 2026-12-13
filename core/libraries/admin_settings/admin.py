"""
Expose the admin base and register settings management on both core sites.
"""

from django.contrib import admin

from core.libraries.admin_settings import get_admin_settings_model
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site

AdminSettings = get_admin_settings_model()


class AdminSettingsAdmin(admin.ModelAdmin):
    """
    Let authorized staff manage the policy for each model in the active schema.

    Use Django's normal permissions so staff can always disable a policy they
    are authorized to edit.
    """

    list_display = ("content_type", "read_only", "post_search_enabled")
    list_filter = ("read_only", "post_search_enabled")
    list_select_related = ("content_type",)
    search_fields = ("content_type__app_label", "content_type__model")


public_admin_site.register(AdminSettings, AdminSettingsAdmin)
private_admin_site.register(AdminSettings, AdminSettingsAdmin)
