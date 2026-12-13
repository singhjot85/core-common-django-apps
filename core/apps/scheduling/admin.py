"""
Public-schema Django Admin configuration for Celery Beat, Results, and Tenant Scheduling.
"""

from django.contrib import admin
from django.utils.translation import gettext_lazy as _
from django_celery_beat.admin import (
    ClockedScheduleAdmin as BaseClockedScheduleAdmin,
    CrontabScheduleAdmin as BaseCrontabScheduleAdmin,
    IntervalScheduleAdmin as BaseIntervalScheduleAdmin,
    PeriodicTaskAdmin as BasePeriodicTaskAdmin,
    SolarScheduleAdmin as BaseSolarScheduleAdmin,
)
from django_celery_beat.models import (
    ClockedSchedule,
    CrontabSchedule,
    IntervalSchedule,
    PeriodicTask,
    PeriodicTasks,
    SolarSchedule,
)
from django_celery_results.admin import (
    GroupResultAdmin as BaseGroupResultAdmin,
    TaskResultAdmin as BaseTaskResultAdmin,
)
from django_celery_results.models import GroupResult, TaskResult

from core.apps.scheduling import get_periodic_task_config_model
from core.libraries.admin_settings.sites import public_admin_site

PeriodicTaskConfig = get_periodic_task_config_model()


class PeriodicTaskConfigInline(admin.StackedInline):
    """
    Inline editor for tenant fan-out settings on a ``PeriodicTask``.
    """

    model = PeriodicTaskConfig
    can_delete = True
    extra = 0
    autocomplete_fields = ("tenants",)
    fields = ("run_for_all_tenants", "run_in_public", "tenants")


@admin.register(PeriodicTaskConfig, site=public_admin_site)
class PeriodicTaskConfigAdmin(admin.ModelAdmin):
    """
    Public admin for managing tenant fan-out configuration of periodic tasks.
    """

    list_display = (
        "periodic_task",
        "run_for_all_tenants",
        "run_in_public",
        "selected_tenant_count",
        "is_task_enabled",
        "created",
    )
    list_filter = ("run_for_all_tenants", "run_in_public", "periodic_task__enabled")
    search_fields = (
        "periodic_task__name",
        "periodic_task__task",
        "tenants__schema_name",
        "tenants__label",
    )
    autocomplete_fields = ("tenants",)
    readonly_fields = ("id", "created", "modified")

    @admin.display(description=_("Selected Tenants"))
    def selected_tenant_count(self, obj) -> int:
        return obj.tenants.count()

    @admin.display(boolean=True, description=_("Schedule Enabled"))
    def is_task_enabled(self, obj) -> bool:
        return bool(obj.periodic_task.enabled)


@admin.register(PeriodicTask, site=public_admin_site)
class PeriodicTaskAdmin(BasePeriodicTaskAdmin):
    """
    Enhanced public admin for ``django_celery_beat.PeriodicTask`` with tenant fan-out visibility.
    """

    dashboard_shortcut_order = 30
    inlines = [PeriodicTaskConfigInline]
    list_display = (
        "name",
        "task",
        "enabled",
        "tenant_targeting",
        "schedule_summary",
        "last_run_at",
        "total_run_count",
        "one_off",
    )
    list_filter = (
        "enabled",
        "one_off",
        "tenant_config__run_for_all_tenants",
        "tenant_config__run_in_public",
        "last_run_at",
    )
    search_fields = ("name", "task", "description")
    ordering = ("-enabled", "name")

    @admin.display(description=_("Tenant Targeting"))
    def tenant_targeting(self, obj) -> str:
        config = getattr(obj, "tenant_config", None)
        if config is None:
            return _("Standard (public)")
        if config.run_for_all_tenants:
            return _("All provisioned tenants")
        count = config.tenants.count()
        return _("Selected ({count})").format(count=count)

    @admin.display(description=_("Schedule"))
    def schedule_summary(self, obj) -> str:
        return str(obj.schedule)


@admin.register(PeriodicTasks, site=public_admin_site)
class PeriodicTasksAdmin(admin.ModelAdmin):
    """
    Public admin for inspecting Celery Beat schedule change-tracking watermark.
    """

    list_display = ("ident", "last_update")
    readonly_fields = ("ident", "last_update")


@admin.register(CrontabSchedule, site=public_admin_site)
class CrontabScheduleAdmin(BaseCrontabScheduleAdmin):
    """
    Public admin for ``CrontabSchedule`` with grouped fieldsets.
    """

    list_display = (
        "minute",
        "hour",
        "day_of_month",
        "month_of_year",
        "day_of_week",
        "timezone",
    )
    list_filter = ("timezone",)
    fields = None
    fieldsets = (
        (_("Time"), {"fields": ("minute", "hour")}),
        (
            _("Date"),
            {"fields": ("day_of_month", "month_of_year", "day_of_week")},
        ),
        (_("Timezone"), {"fields": ("timezone",)}),
    )


@admin.register(IntervalSchedule, site=public_admin_site)
class IntervalScheduleAdmin(BaseIntervalScheduleAdmin):
    """Public admin for ``IntervalSchedule``."""


@admin.register(ClockedSchedule, site=public_admin_site)
class ClockedScheduleAdmin(BaseClockedScheduleAdmin):
    """Public admin for ``ClockedSchedule``."""


@admin.register(SolarSchedule, site=public_admin_site)
class SolarScheduleAdmin(BaseSolarScheduleAdmin):
    """Public admin for ``SolarSchedule``."""


@admin.register(TaskResult, site=public_admin_site)
class TaskResultAdmin(BaseTaskResultAdmin):
    """
    Enhanced public admin for inspecting Celery task execution results.
    """

    dashboard_shortcut_order = 40
    list_display = (
        "task_id",
        "task_name",
        "status",
        "worker",
        "date_created",
        "date_done",
    )
    list_filter = ("status", "date_done", "task_name", "worker")
    search_fields = ("task_id", "task_name", "worker", "status")
    date_hierarchy = "date_done"
    ordering = ("-date_done",)


@admin.register(GroupResult, site=public_admin_site)
class GroupResultAdmin(BaseGroupResultAdmin):
    """
    Enhanced public admin for inspecting Celery group execution results.
    """

    list_display = ("group_id", "date_created", "date_done")
    list_filter = ("date_done",)
    search_fields = ("group_id",)
    date_hierarchy = "date_done"
    ordering = ("-date_done",)
