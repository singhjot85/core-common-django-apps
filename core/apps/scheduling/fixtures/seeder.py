"""
Fixture seeders for scheduling (CrontabSchedule, PeriodicTask, PeriodicTaskConfig).
"""

from __future__ import annotations

from django.conf import settings
from django_celery_beat.models import CrontabSchedule, PeriodicTask

from core.apps.scheduling import get_periodic_task_config_model
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject

PeriodicTaskConfig = get_periodic_task_config_model()


class PeriodicTaskMethod(GetorCreateObject):
    """
    Resolve forward schedule relations (e.g. ``crontab``) before ``PeriodicTask.save()``
    since ``PeriodicTask.validate_unique()`` requires one schedule FK at insert time.
    """

    SCHEDULE_FIELDS = ("crontab", "interval", "clocked", "solar")

    def split_fields(self, prepared_fields, seeder):
        lookups, defaults, related_fields = super().split_fields(
            prepared_fields, seeder
        )
        for field in list(related_fields):
            if field.field_name in self.SCHEDULE_FIELDS:
                defaults[field.field_name] = field.create_related_instance(None)
                related_fields.remove(field)
        return lookups, defaults, related_fields


class CrontabScheduleSeeder(BaseSeeder):
    """Child fixture seeder for ``django_celery_beat.CrontabSchedule``."""

    is_root: bool = False
    method = GetorCreateObject(
        model=CrontabSchedule,
        lookup_fields=[
            "minute",
            "hour",
            "day_of_week",
            "day_of_month",
            "month_of_year",
        ],
        default_fields=[],
    )


class PeriodicTaskConfigSeeder(BaseSeeder):
    """Child fixture seeder for ``PeriodicTaskConfig``."""

    is_root: bool = False
    method = GetorCreateObject(
        model=PeriodicTaskConfig,
        lookup_fields=["periodic_task"],
        default_fields=["run_for_all_tenants", "run_in_public"],
    )


class PeriodicTaskSeeder(BaseSeeder):
    """
    Production fixture seeder for ``PeriodicTask`` with nested ``CrontabSchedule``
    and ``PeriodicTaskConfig`` via ``related_seeder_map``.
    """

    is_fixture: bool = True
    tenant_type: str = getattr(settings, "TENANT_TYPE_PUBLIC", "public")

    loader = FileBasedLoader(
        dir_name="periodic_task",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = PeriodicTaskMethod(
        model=PeriodicTask,
        related_seeder_map={
            "crontab": CrontabScheduleSeeder,
            "tenant_config": PeriodicTaskConfigSeeder,
        },
        lookup_fields=["name"],
        default_fields=["task", "enabled", "crontab", "tenant_config"],
    )
