from django.contrib import admin

from core.apps.communications import (
    get_email_log_model,
    get_email_template_model,
    get_sms_log_model,
    get_sms_template_model,
)
from core.libraries.admin_settings.sites import private_admin_site
from core.libraries.admin_settings.utils import CoreAdminBase

EmailLog = get_email_log_model()
EmailTemplate = get_email_template_model()
SMSLog = get_sms_log_model()
SMSTemplate = get_sms_template_model()


@admin.register(SMSLog, site=private_admin_site)
class SMSLogAdmin(CoreAdminBase):
    """
    Admin configuration for SMSLog model on the private tenant site.
    """

    dashboard_shortcut_order = 50
    list_display = ("id", "recipient", "status", "backend", "created")
    list_filter = ("status", "backend")
    search_fields = ("recipient",)


@admin.register(SMSTemplate, site=private_admin_site)
class SMSTemplateAdmin(CoreAdminBase):
    """
    Admin configuration for SMSTemplate model on the private tenant site.
    """

    list_display = ("id", "interface_type", "version", "is_active")
    list_filter = ("interface_type", "is_active")
    search_fields = ("interface_type",)


@admin.register(EmailLog, site=private_admin_site)
class EmailLogAdmin(CoreAdminBase):
    """
    Admin configuration for EmailLog model on the private tenant site.
    """

    dashboard_shortcut_order = 40
    list_display = ("id", "recipient", "subject", "status", "backend", "created")
    list_filter = ("status", "backend")
    search_fields = ("recipient", "subject")


@admin.register(EmailTemplate, site=private_admin_site)
class EmailTemplateAdmin(CoreAdminBase):
    """
    Admin configuration for EmailTemplate model on the private tenant site.
    """

    list_display = ("id", "interface_type", "subject", "version", "is_active")
    list_filter = ("interface_type", "is_active")
    search_fields = ("interface_type", "subject")
