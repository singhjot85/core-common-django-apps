"""
Exercise scheduling task publication and its configuration contract.
"""

from uuid import uuid4

import pytest
from celery import shared_task
from django.core.cache import cache
from django.db import connection, transaction
from django_tenants.utils import schema_context

from core.apps.scheduling.utils import TaskConfig, import_task, queue_task
from core.libraries.swappable_settings import CoreException

CALLS = []


@shared_task(bind=True, name="tests.scheduling.record_publication")
def record_publication(self, value):
    """
    Record an eagerly executed task's value and active schema.
    """
    CALLS.append((value, connection.schema_name))


@pytest.fixture(autouse=True)
def clear_calls():
    """
    Start each scenario with no observed task executions.
    """
    CALLS.clear()


class TestTaskResolution:
    def test_import_task_resolves_dotted_task(self):
        """
        Resolve a registered task from its Python module path.
        """
        task = import_task("core.tests.scheduling.test_utils.record_publication")

        assert task.name == record_publication.name

    @pytest.mark.parametrize("path", ["missing", "json.dumps", "unknown.module.task"])
    def test_import_task_rejects_invalid_path(self, path):
        """
        Reject missing paths and exported objects that are not Django tasks.
        """
        with pytest.raises(CoreException, match="SCH001"):
            import_task(path)


class TestTaskConfig:
    @pytest.mark.parametrize("mode", ["long_term", "permanent"])
    def test_validate_rejects_unavailable_mode(self, mode):
        """
        Reject guard modes that have no implementation.
        """
        config = TaskConfig(**{mode: True})

        with pytest.raises(CoreException, match="SCH003"):
            config.validate(options={}, task=record_publication)

    @pytest.mark.parametrize("timeout", [0, -1, True, "60"])
    def test_validate_rejects_invalid_short_term_timeout(self, timeout):
        """
        Require a positive integer cache timeout for short-term guarding.
        """
        config = TaskConfig(idempotency_timeout=timeout)

        with pytest.raises(CoreException, match="SCH002"):
            config.validate(options={}, task=record_publication)

    @pytest.mark.parametrize("key", ["", 17])
    def test_validate_rejects_invalid_key(self, key):
        """
        Require a nonempty string for a caller publication key.
        """
        config = TaskConfig(idempotency_key=key)

        with pytest.raises(CoreException, match="SCH004"):
            config.validate(options={}, task=record_publication)

    def test_get_default_config_returns_valid_defaults(self):
        """
        Build defaults without requiring a task at construction time.
        """
        config = TaskConfig.get_default_config()

        assert config.short_term is True
        assert config.on_commit is False

    def test_constructor_ignores_unknown_field(self):
        """
        Ignore fields outside the supported configuration set.
        """
        config = TaskConfig(unknown_option=True)

        assert not hasattr(config, "unknown_option")
        assert config.short_term is True


@pytest.mark.django_db
class TestConfiguredPublication:
    def test_immediate_publish_returns_result_and_runs_task(self):
        """
        Publish immediately and return Celery's result for a new body.
        """
        value = str(uuid4())
        config = TaskConfig(on_commit=False)

        result = config.queue_task(record_publication, value, options={})

        assert result is not None
        assert CALLS == [(value, connection.schema_name)]

    def test_repeated_key_suppresses_second_publish(self):
        """
        Publish once for a caller key within the cache window.
        """
        key = str(uuid4())
        config = TaskConfig(on_commit=False, idempotency_key=key)

        first = config.queue_task(record_publication, "first", options={})
        duplicate = config.queue_task(record_publication, "second", options={})

        assert first is not None
        assert duplicate is None
        assert CALLS == [("first", connection.schema_name)]

    def test_reused_config_derives_key_from_each_body(self):
        """
        Keep distinct task bodies separate when reusing one config.
        """
        config = TaskConfig(on_commit=False)
        first_value = str(uuid4())
        second_value = str(uuid4())

        first = config.queue_task(record_publication, first_value, options={})
        second = config.queue_task(record_publication, second_value, options={})
        duplicate = config.queue_task(record_publication, first_value, options={})

        assert first is not None
        assert second is not None
        assert duplicate is None
        assert CALLS == [
            (first_value, connection.schema_name),
            (second_value, connection.schema_name),
        ]
        assert config.idempotency_key is None

    def test_commit_callback_publishes_after_transaction(self, run_on_commit):
        """
        Wait for commit before reserving and publishing a task.
        """
        value = str(uuid4())
        config = TaskConfig(on_commit=True)

        with run_on_commit() as callbacks:
            result = config.queue_task(record_publication, value, options={})
            assert CALLS == []

        assert result is None
        assert len(callbacks) == 1
        assert CALLS == [(value, connection.schema_name)]

    def test_rollback_does_not_reserve_key(self, run_on_commit):
        """
        A rolled-back transaction leaves its key free for another publish.
        """
        key = str(uuid4())
        config = TaskConfig(on_commit=True, idempotency_key=key)

        def queue_then_rollback():
            with transaction.atomic():
                config.queue_task(record_publication, "after", options={})
                raise RuntimeError("rollback")

        with run_on_commit() as callbacks:
            with pytest.raises(RuntimeError, match="rollback"):
                queue_then_rollback()

        assert callbacks == []
        assert CALLS == []
        config.on_commit = False
        assert config.queue_task(record_publication, "after", options={}) is not None
        assert CALLS == [("after", connection.schema_name)]

    def test_cache_failure_raises_instead_of_dropping_task(self, monkeypatch):
        """
        Report an unavailable cache and leave the task unpublished.
        """
        config = TaskConfig(on_commit=False, idempotency_key=str(uuid4()))

        def fail_add(*args, **kwargs):
            raise ConnectionError("cache unavailable")

        monkeypatch.setattr(cache, "add", fail_add)

        with pytest.raises(CoreException, match="SCH006"):
            config.queue_task(record_publication, "blocked", options={})

        assert CALLS == []

    def test_failed_publish_releases_its_reservation(self):
        """
        A task body error frees the key for a corrected publish.
        """
        config = TaskConfig(on_commit=False, idempotency_key=str(uuid4()))

        with pytest.raises(TypeError):
            config.queue_task(record_publication, options={})
        retry = config.queue_task(record_publication, "corrected", options={})

        assert retry is not None
        assert CALLS == [("corrected", connection.schema_name)]

    def test_same_key_is_scoped_to_schema(self, second_tenant):
        """
        The same caller key can publish once in each tenant schema.
        """
        key = str(uuid4())
        config = TaskConfig(on_commit=False, idempotency_key=key)
        first_schema = connection.schema_name

        first = config.queue_task(record_publication, "tenant", options={})
        with schema_context(second_tenant.schema_name):
            second = config.queue_task(record_publication, "tenant", options={})

        assert first is not None
        assert second is not None
        assert CALLS == [
            ("tenant", first_schema),
            ("tenant", second_tenant.schema_name),
        ]

    def test_public_wrapper_publishes_with_defaults(self):
        """
        Publish through the public wrapper with default options.
        """
        value = str(uuid4())

        result = queue_task(record_publication, value)

        assert result is not None
        assert CALLS == [(value, connection.schema_name)]
