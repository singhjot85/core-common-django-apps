"""
Django Admin registration for ``Configuration`` and ``ConfigurationSchema`` with ``django-jsonform``.
"""

from constance.admin import Config, ConstanceAdmin
from django.contrib import admin
from django_jsonform.widgets import JSONFormWidget

from core.libraries.swappable_settings import (
    get_configuration_model,
    get_configuration_schema_model,
)
from core.utils.admin import private_admin_site, public_admin_site

Configuration = get_configuration_model()
ConfigurationSchema = get_configuration_schema_model()


@admin.register(Configuration, site=private_admin_site)
class ConfigurationAdmin(admin.ModelAdmin):
    """
    Admin configuration for Database Configurations.
    """

    list_display = (
        "name",
        "interface_type",
        "version",
        "schema",
        "created",
        "modified",
    )
    list_filter = ("interface_type", "created")
    search_fields = ("name", "interface_type")
    readonly_fields = ("id", "version", "created", "modified")

    def get_form(self, request, obj=None, change=False, **kwargs):
        """
        Attach ``JSONFormWidget`` to ``details`` when a matching ``ConfigurationSchema`` exists.
        """
        form = super().get_form(request, obj=obj, change=change, **kwargs)
        if obj and obj.interface_type and "details" in form.base_fields:
            schema_obj = (
                obj.schema
                or ConfigurationSchema.objects.filter(
                    interface_type=obj.interface_type,
                    is_removed=False,
                )
                .order_by("-created")
                .first()
            )
            if schema_obj and isinstance(schema_obj.schema, dict) and schema_obj.schema:
                form.base_fields["details"].widget = JSONFormWidget(
                    schema=schema_obj.schema
                )
        return form


@admin.register(ConfigurationSchema, site=private_admin_site)
class ConfigurationSchemaAdmin(admin.ModelAdmin):
    """
    Admin configuration for Configuration Schemas.
    """

    list_display = ("interface_type", "created", "modified", "is_removed")
    list_filter = ("interface_type", "is_removed")
    search_fields = ("interface_type",)
    readonly_fields = ("id", "created", "modified")


class CoreConstanceAdmin(ConstanceAdmin):
    """
    Constance admin with full-width changelist layout override.
    """

    class Media:
        css = {
            "all": ("swappable_settings/css/constance_overrides.css",),
        }


public_admin_site.register([Config], CoreConstanceAdmin)
private_admin_site.register([Config], CoreConstanceAdmin)
