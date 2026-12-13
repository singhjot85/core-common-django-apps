"""
Admin site registrations for email logs and versioned email templates.
"""

from django.contrib import admin

from core.apps.integrations.email import (
    get_email_log_model,
    get_email_template_model,
)
from core.libraries.admin_settings.sites import private_admin_site

EmailLog = get_email_log_model()
EmailTemplate = get_email_template_model()


@admin.register(EmailLog, site=private_admin_site)
class EmailLogAdmin(admin.ModelAdmin):
    """
    Admin configuration for EmailLog model on the private tenant site.
    """

    dashboard_shortcut_order = 40
    list_display = ("id", "recipient", "subject", "status", "backend", "created")
    list_filter = ("status", "backend")
    search_fields = ("recipient", "subject")


@admin.register(EmailTemplate, site=private_admin_site)
class EmailTemplateAdmin(admin.ModelAdmin):
    """
    Admin configuration for EmailTemplate model on the private tenant site.
    """

    list_display = ("id", "interface_type", "subject", "version", "is_active")
    list_filter = ("interface_type", "is_active")
    search_fields = ("interface_type", "subject")
