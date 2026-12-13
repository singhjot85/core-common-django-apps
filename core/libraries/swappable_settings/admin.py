"""
Django Admin registration for ``Configuration`` and ``ConfigurationSchema`` with ``django-jsonform``.
"""

from constance.admin import Config, ConstanceAdmin
from django.contrib import admin
from django_jsonform.widgets import JSONFormWidget

from core.libraries.admin_settings.sites import private_admin_site, public_admin_site
from core.libraries.swappable_settings import (
    get_configuration_model,
    get_configuration_schema_model,
)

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
    Constance admin with full-width changelist layout and structured fieldset headers.
    """

    change_list_template = "admin/swappable_settings/constance_change_list.html"

    class Media:
        css = {
            "all": ("swappable_settings/css/constance_overrides.css",),
        }
        js = ("swappable_settings/js/constance_admin.js",)

    @staticmethod
    def parse_fieldset_meta(raw_title: str) -> dict[str, str]:
        """
        Parse a ``CONSTANCE_CONFIG_FIELDSETS`` key into display metadata.

        Keys ending with ``_SETTINGS`` resolve to ``source="AppSettings"`` and a
        title-cased ``app_label``; all other keys resolve to
        ``source="RawConstances"`` and ``app_label="None"``.
        """
        if raw_title.endswith("_SETTINGS"):
            app_name = raw_title.removesuffix("_SETTINGS").replace("_", " ").title()
            return {
                "source": "AppSettings",
                "app_label": app_name,
                "raw_key": raw_title,
            }
        return {
            "source": "RawConstances",
            "app_label": "None",
            "raw_key": raw_title,
        }

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context=extra_context)
        if hasattr(response, "context_data") and response.context_data:
            for fieldset in response.context_data.get("fieldsets", []):
                fieldset.update(self.parse_fieldset_meta(fieldset["title"]))
        return response


public_admin_site.register([Config], CoreConstanceAdmin)
private_admin_site.register([Config], CoreConstanceAdmin)
