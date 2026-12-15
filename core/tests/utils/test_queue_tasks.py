"""Tests for ``core.utils.tasks.queue_task``. Sketch: adjust the marked imports to your layout."""

import pytest
from celery import shared_task
from django.db import transaction

from core.utils.tasks import TaskQueuingException, queue_task

CALLS: list = []


@shared_task(name="tests.utils.record_call")
def record_call(value=None):
    """Test task that records its argument so tests can observe execution."""
    CALLS.append(value)


@pytest.fixture(autouse=True)
def _reset_calls():
    """Start every test with an empty call log."""
    CALLS.clear()


@pytest.mark.django_db
class TestQueueTask:
    def test_on_commit_defers_dispatch_until_commit(
        self, django_capture_on_commit_callbacks
    ):
        """With on_commit=True nothing runs until the transaction commits."""
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            queue_task(record_call, task_args=(1,))

            assert CALLS == []
        assert len(callbacks) == 1

        callbacks[0]()
        assert CALLS == [1]

    def test_on_commit_false_runs_immediately_and_returns_result(self):
        """With on_commit=False the task is dispatched at once and a result is returned."""
        result = queue_task(record_call, on_commit=False, task_args=(2,))

        assert CALLS == [2]
        assert result is not None

    def test_celery_auto_populates_task_id(self):
        """Celery auto-populates a unique task_id when queuing without an override."""
        first = queue_task(record_call, on_commit=False, task_args=(3,))
        second = queue_task(record_call, on_commit=False, task_args=(4,))

        assert first.id
        assert second.id
        assert first.id != second.id
        assert CALLS == [3, 4]

    def test_rolled_back_transaction_does_not_dispatch(
        self, django_capture_on_commit_callbacks
    ):
        """A task queued inside a rolled-back atomic block is never dispatched."""

        def _queue_and_fail():
            with transaction.atomic():
                queue_task(record_call, task_args=(5,))
                raise RuntimeError("force rollback")

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with pytest.raises(RuntimeError):
                _queue_and_fail()

        assert callbacks == []
        assert CALLS == []

    def test_rejects_invalid_task_type(self):
        """Passing something that is not a task raises TaskQueuingException."""
        with pytest.raises(TaskQueuingException):
            queue_task(lambda: None)
