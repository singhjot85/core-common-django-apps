"""
Tests for multi-tenant Celery Beat scheduling, PeriodicTaskConfig, and public admins.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.db import connection
from django_celery_beat.models import (
    ClockedSchedule,
    CrontabSchedule,
    IntervalSchedule,
    PeriodicTask,
    PeriodicTasks,
    SolarSchedule,
)
from django_celery_beat.schedulers import ModelEntry
from django_celery_results.models import GroupResult, TaskResult
from django_tenants.utils import schema_context

from core.apps.scheduling import get_periodic_task_config_model
from core.apps.scheduling.beat.database_scheduler import TenantDatabaseScheduler
from core.apps.scheduling.celery.tenant_aware import switch_schema_context
from core.apps.tenants.constants import TenantStatus
from core.apps.tenants.factories import TenantFactory
from core.libraries.admin_settings.sites import private_admin_site, public_admin_site

PeriodicTaskConfig = get_periodic_task_config_model()


def _make_scheduler():
    scheduler = TenantDatabaseScheduler.__new__(TenantDatabaseScheduler)
    scheduler.app = MagicMock()
    scheduler.app.tasks = {}
    scheduler._tasks_since_sync = 0
    scheduler.sync_every = 100
    scheduler.sync_every_tasks = None
    scheduler.should_sync = MagicMock(return_value=False)
    scheduler._do_sync = MagicMock()
    scheduler.send_task = MagicMock(return_value=SimpleNamespace(id="mock-task-id"))
    scheduler.reserve = MagicMock()
    return scheduler


@pytest.mark.django_db
class TestPeriodicTaskConfigTargeting:
    """Verify tenant targeting logic on PeriodicTaskConfig."""

    @pytest.fixture(autouse=True)
    def _use_public_schema(self):
        with schema_context("public"):
            yield

    def test_run_for_all_tenants_targets_only_provisioned_tenants(self):
        t_ready_1 = TenantFactory(
            schema_name="alpha", is_active=True, status=TenantStatus.READY
        )
        t_ready_2 = TenantFactory(
            schema_name="beta", is_active=True, status=TenantStatus.READY
        )
        TenantFactory(
            schema_name="inactive_t", is_active=False, status=TenantStatus.READY
        )
        TenantFactory(
            schema_name="prov_t", is_active=True, status=TenantStatus.PROVISIONING
        )
        TenantFactory(
            schema_name="removed_t",
            is_active=True,
            is_removed=True,
            status=TenantStatus.READY,
        )

        schedule = IntervalSchedule.objects.create(
            every=10, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="all-tenants-job", task="core.fake.task", interval=schedule
        )
        config = PeriodicTaskConfig.objects.create(
            periodic_task=task, run_for_all_tenants=True
        )
        # Explicit M2M should be ignored when run_for_all_tenants=True
        config.tenants.add(t_ready_1)

        target_schemas = set(
            config.get_target_tenants().values_list("schema_name", flat=True)
        )
        assert {t_ready_1.schema_name, t_ready_2.schema_name}.issubset(target_schemas)
        assert "inactive_t" not in target_schemas
        assert "prov_t" not in target_schemas
        assert "removed_t" not in target_schemas

    def test_explicit_targeting_filters_through_provisioned(self):
        t_selected = TenantFactory(
            schema_name="sel_ready", is_active=True, status=TenantStatus.READY
        )
        t_inactive = TenantFactory(
            schema_name="sel_inactive", is_active=False, status=TenantStatus.READY
        )
        TenantFactory(
            schema_name="unselected_ready", is_active=True, status=TenantStatus.READY
        )

        schedule = IntervalSchedule.objects.create(
            every=10, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="explicit-job", task="core.fake.task", interval=schedule
        )
        config = PeriodicTaskConfig.objects.create(
            periodic_task=task, run_for_all_tenants=False
        )
        config.tenants.add(t_selected, t_inactive)

        target_schemas = list(
            config.get_target_tenants().values_list("schema_name", flat=True)
        )
        assert target_schemas == ["sel_ready"]

    def test_run_in_public_flag_controls_public_schema_inclusion(self):
        TenantFactory(schema_name="public", is_active=True, status=TenantStatus.READY)
        TenantFactory(schema_name="tenant_x", is_active=True, status=TenantStatus.READY)
        schedule = IntervalSchedule.objects.create(
            every=10, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="public-flag-job", task="core.fake.task", interval=schedule
        )

        # Default run_in_public=False excludes public even when run_for_all_tenants=True
        config = PeriodicTaskConfig.objects.create(
            periodic_task=task, run_for_all_tenants=True, run_in_public=False
        )
        schemas = set(config.get_target_tenants().values_list("schema_name", flat=True))
        assert "public" not in schemas
        assert "tenant_x" in schemas

        # run_in_public=True with run_for_all_tenants=True includes public
        config.run_in_public = True
        config.save(update_fields=["run_in_public"])
        schemas = set(config.get_target_tenants().values_list("schema_name", flat=True))
        assert {"public", "tenant_x"}.issubset(schemas)

        # run_in_public=True with run_for_all_tenants=False and empty tenants targets only public
        config.run_for_all_tenants = False
        config.save(update_fields=["run_for_all_tenants"])
        schemas = list(
            config.get_target_tenants().values_list("schema_name", flat=True)
        )
        assert schemas == ["public"]

    def test_empty_targeting_returns_empty_queryset(self):
        TenantFactory(
            schema_name="ready_not_selected", is_active=True, status=TenantStatus.READY
        )
        schedule = IntervalSchedule.objects.create(
            every=10, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="empty-job", task="core.fake.task", interval=schedule
        )
        config = PeriodicTaskConfig.objects.create(
            periodic_task=task, run_for_all_tenants=False
        )

        assert list(config.get_target_tenants()) == []


@pytest.mark.django_db
class TestTenantDatabaseScheduler:
    """Verify TenantDatabaseScheduler.apply_entry fan-out, isolation, and fallback."""

    @pytest.fixture(autouse=True)
    def _use_public_schema(self):
        with schema_context("public"):
            yield

    def test_unconfigured_task_retains_standard_beat_behavior(self):
        schedule = IntervalSchedule.objects.create(
            every=30, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="standard-job", task="core.standard.task", interval=schedule
        )
        entry = ModelEntry(task)

        scheduler = _make_scheduler()
        with patch(
            "django_celery_beat.schedulers.DatabaseScheduler.apply_entry"
        ) as mock_super_apply:
            scheduler.apply_entry(entry)
            mock_super_apply.assert_called_once_with(entry, producer=None)

    def test_empty_targeting_dispatches_nothing(self):
        schedule = IntervalSchedule.objects.create(
            every=30, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="empty-fanout", task="core.fanout.task", interval=schedule
        )
        PeriodicTaskConfig.objects.create(periodic_task=task, run_for_all_tenants=False)
        entry = ModelEntry(task)

        scheduler = _make_scheduler()
        scheduler.apply_entry(entry)

        scheduler.send_task.assert_not_called()
        scheduler.reserve.assert_not_called()

    def test_fanout_propagates_schema_header_and_preserves_options(self):
        t1 = TenantFactory(
            schema_name="fan_one", is_active=True, status=TenantStatus.READY
        )
        t2 = TenantFactory(
            schema_name="fan_two", is_active=True, status=TenantStatus.READY
        )

        schedule = IntervalSchedule.objects.create(
            every=60, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="fanout-job",
            task="core.fanout.task",
            interval=schedule,
            args='["arg1"]',
            kwargs='{"flag": true}',
            queue="sentinel.default",
            headers='{"x-origin": "beat"}',
        )
        config = PeriodicTaskConfig.objects.create(
            periodic_task=task, run_for_all_tenants=False
        )
        config.tenants.add(t1, t2)
        entry = ModelEntry(task)
        original_headers = dict(entry.options.get("headers") or {})

        scheduler = _make_scheduler()
        scheduler.apply_entry(entry)

        assert scheduler.send_task.call_count == 2
        dispatched_schemas = set()
        for call in scheduler.send_task.call_args_list:
            args, kwargs = call
            assert args[0] == "core.fanout.task"
            assert args[1] == ["arg1"]
            assert args[2] == {"flag": True}
            assert kwargs["queue"] == "sentinel.default"
            assert kwargs["headers"]["x-origin"] == "beat"
            dispatched_schemas.add(kwargs["headers"]["_schema_name"])

        assert dispatched_schemas == {"fan_one", "fan_two"}
        # Shared entry.options must not be mutated
        assert "_schema_name" not in (entry.options.get("headers") or {})
        assert (entry.options.get("headers") or {}) == original_headers
        # Single-tick lifecycle: reserve not called per tenant, sync counter incremented once
        scheduler.reserve.assert_not_called()
        assert scheduler._tasks_since_sync == 1

    def test_partial_publication_failure_does_not_abort_remaining_tenants(self):
        t1 = TenantFactory(
            schema_name="fail_first", is_active=True, status=TenantStatus.READY
        )
        t2 = TenantFactory(
            schema_name="succeed_second", is_active=True, status=TenantStatus.READY
        )

        schedule = IntervalSchedule.objects.create(
            every=60, period=IntervalSchedule.SECONDS
        )
        task = PeriodicTask.objects.create(
            name="partial-fail", task="core.fanout.task", interval=schedule
        )
        config = PeriodicTaskConfig.objects.create(
            periodic_task=task, run_for_all_tenants=False
        )
        config.tenants.add(t1, t2)
        entry = ModelEntry(task)

        registered_task = MagicMock()
        registered_task.apply_async.side_effect = [
            RuntimeError("broker hiccup"),
            SimpleNamespace(id="ok-2"),
        ]

        scheduler = _make_scheduler()
        scheduler.app.tasks = {"core.fanout.task": registered_task}
        scheduler.apply_entry(entry)

        assert registered_task.apply_async.call_count == 2
        assert scheduler._tasks_since_sync == 1


@pytest.mark.django_db
class TestSchedulingAdminAndSchemaSwitch:
    """Verify public-only admin registration and tenant-to-tenant schema switching."""

    def test_celery_beat_and_results_registered_only_on_public_admin_site(self):
        public_models = (
            PeriodicTaskConfig,
            PeriodicTask,
            PeriodicTasks,
            CrontabSchedule,
            IntervalSchedule,
            ClockedSchedule,
            SolarSchedule,
            TaskResult,
            GroupResult,
        )
        for model in public_models:
            assert model in public_admin_site._registry
            assert model not in private_admin_site._registry

    def test_switch_schema_context_between_tenants(self):
        with schema_context("public"):
            t1 = TenantFactory(
                schema_name="ctx_one", is_active=True, status=TenantStatus.READY
            )
            t2 = TenantFactory(
                schema_name="ctx_two", is_active=True, status=TenantStatus.READY
            )

        connection.set_tenant(t1, include_public=True)
        task = MagicMock()
        task.request = SimpleNamespace(headers={"_schema_name": t2.schema_name})

        try:
            with patch("django_tenants.utils.get_tenant_model") as mock_get_tenant:
                mock_get_tenant.return_value.objects.get.return_value = t2
                switch_schema_context(task, kwargs={})
                assert connection.schema_name == t2.schema_name
        finally:
            connection.set_schema_to_public()
