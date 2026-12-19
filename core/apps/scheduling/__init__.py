"""
Scheduling application: Tenant-aware Celery app, Beat scheduler, and public admin.
"""

import typing

from django.apps import apps as django_apps
from django.conf import settings

from core.apps.scheduling.app_settings import SchedulingSettings

app_settings: SchedulingSettings = SchedulingSettings()

if typing.TYPE_CHECKING:
    from core.apps.scheduling.models_abstract import AbstractPeriodicTaskConfig


def get_periodic_task_config_model():
    """
    Return the active swappable ``PeriodicTaskConfig`` model.
    """
    return typing.cast(
        type["AbstractPeriodicTaskConfig"],
        django_apps.get_model(
            settings.SCHEDULING_PERIODIC_TASK_CONFIG_MODEL, require_ready=False
        ),
    )


__all__ = [
    "get_periodic_task_config_model",
]
