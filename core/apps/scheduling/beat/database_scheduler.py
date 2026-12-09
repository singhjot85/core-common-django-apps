"""
Multi-tenant Celery Beat database scheduler.
"""

from __future__ import annotations

import logging
import typing

from django.core.exceptions import ObjectDoesNotExist
from django_celery_beat.schedulers import DatabaseScheduler

if typing.TYPE_CHECKING:
    from celery.beat import ScheduleEntry
    from kombu import Producer

    from core.apps.scheduling.models_abstract import AbstractPeriodicTaskConfig

LOGGER = logging.getLogger(__name__)


class TenantDatabaseScheduler(DatabaseScheduler):
    """
    ``DatabaseScheduler`` extension that fans out periodic tasks across eligible
    provisioned tenants when a ``PeriodicTaskConfig`` is attached.

    Tasks without a ``PeriodicTaskConfig`` retain standard Celery Beat behavior.
    """

    def enabled_models_qs(self):
        return super().enabled_models_qs().select_related("tenant_config")

    @staticmethod
    def _get_task_config(
        entry: ScheduleEntry,
    ) -> AbstractPeriodicTaskConfig | None:
        model = getattr(entry, "model", None)
        if model is None:
            return None
        try:
            return model.tenant_config
        except ObjectDoesNotExist:
            return None

    def apply_entry(
        self, entry: ScheduleEntry, producer: Producer | None = None
    ) -> None:
        config = self._get_task_config(entry)
        if config is None:
            super().apply_entry(entry, producer=producer)
            return

        target_tenants = list(config.get_target_tenants().only("id", "schema_name"))
        if not target_tenants:
            LOGGER.info(
                "Scheduler: Skipping due task %s (%s); no eligible provisioned tenants.",
                entry.name,
                entry.task,
            )
            return

        LOGGER.info(
            "Scheduler: Fanning out due task %s (%s) to %d tenant(s).",
            entry.name,
            entry.task,
            len(target_tenants),
        )

        entry_args = entry.args() if callable(entry.args) else entry.args
        entry_kwargs = entry.kwargs() if callable(entry.kwargs) else entry.kwargs
        base_options = dict(entry.options or {})
        base_headers = dict(base_options.get("headers") or {})
        task = self.app.tasks.get(entry.task)

        try:
            for tenant in target_tenants:
                tenant_options = {
                    **base_options,
                    "headers": {
                        **base_headers,
                        "_schema_name": tenant.schema_name,
                    },
                }
                try:
                    if task is not None:
                        result = task.apply_async(
                            entry_args,
                            entry_kwargs,
                            producer=producer,
                            **tenant_options,
                        )
                    else:
                        result = self.send_task(
                            entry.task,
                            entry_args,
                            entry_kwargs,
                            producer=producer,
                            **tenant_options,
                        )
                    task_id = getattr(result, "id", None)
                    LOGGER.debug(
                        "Scheduler: Sent %s (%s) for schema '%s' (task_id=%s).",
                        entry.name,
                        entry.task,
                        tenant.schema_name,
                        task_id,
                    )
                except Exception as exc:
                    LOGGER.exception(
                        "Scheduler: Failed dispatching %s (%s) for schema '%s': %s",
                        entry.name,
                        entry.task,
                        tenant.schema_name,
                        exc,
                    )
        finally:
            self._tasks_since_sync += 1
            if self.should_sync():
                self._do_sync()
