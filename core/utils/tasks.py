import typing
from importlib import import_module

from celery.contrib.django.task import DjangoTask

if typing.TYPE_CHECKING:
    from celery.result import AsyncResult


class TaskQueuingException(Exception):
    """
    Exception raised while queuing a task
    """

    pass


def import_task(task_path: str) -> DjangoTask:
    """
    Import a task based on task_name passed. Task naming convention:

    >>> "apps.crm.tasks.sync_customer_data"

    Args:
        task_path (str): Fully Qualified python path to the task.
    Returns:
        Imported task
    """
    try:
        path, task_name = task_path.rsplit(".", 1)
        task = import_module(path).__getattribute__(task_name)
    except Exception as e:
        raise ImportError("Error Getting Celery Task instance") from e

    return task


def queue_task(
    task: typing.Union[str, "DjangoTask"],
    on_commit: bool = True,
    ignore_result: bool = True,
    task_args=None,
    task_kwargs=None,
    *args,
    **kwargs,
) -> typing.Optional["AsyncResult"]:
    """
    A wrapper over celery's `task.delay`/`task.apply_async` to standardize task queuing.
    This wrapper makes it easier to modify task queuing behaviour.

    Celery auto-populates ``task_id``; do not override it for deduplication because
    Celery brokers do not deduplicate messages by ``task_id``.

    TODO: Implement true task-level idempotency when required:
    1. Atomic Cache Locks (``cache.add`` / Redis ``SET NX EX``):
       Acquire a lock keyed by ``<schema>:<task_name>:<idempotency_key>`` inside
       the ``on_commit`` callback or ``TenantAwareTask`` execution wrapper (never
       before commit, so rolled-back transactions do not poison the key).
    2. DB-backed Idempotency for Critical Side Effects:
       Pair cache deduplication with a DB guard inside ``transaction.atomic()``
       (e.g., ``select_for_update()`` + status check or a unique idempotency
       record) for operations that must never execute twice across cache eviction
       or TTL expiry.

    Args:
        task (str, DjangoTask): Task name as a strigified path to task, or the task function itself
        on_commit (bool): Whether to queue task after current db-transaction commit or not.
            defaults to True.
        ignore_result (bool): Whether to save the results of django tasks to result backend or not.
            default to True.
        task_args (tuple, optional): Set of argument's to be passed to the task directly.
            Defaults to None.
        task_kwargs (dict, optional): Set of keyword arguments to be passed to the task directly.
            Defaults to None.

    Kwargs:
        queue_name (str, optional): Task queue name, in which the task is to be pushed.
            default's to None

    Returns:
        (AsyncResult, None): Instance of celery's AsyncResult
            NOTE: Before using AsyncResult always check if result is available i.e. `AsyncResult.ready()`
    """
    task_args = task_args or tuple()
    task_kwargs = task_kwargs or {}

    if "queue_name" in kwargs:
        kwargs["queue"] = kwargs.pop("queue_name")

    if isinstance(task, str):
        task = import_task(task)

    if not isinstance(task, DjangoTask):
        raise TaskQueuingException("Invalid argument type for task!")

    task: DjangoTask

    kwargs["ignore_result"] = ignore_result

    if on_commit:
        task.apply_async_on_commit(args=task_args, kwargs=task_kwargs, *args, **kwargs)  # noqa: B026
    else:
        return task.apply_async(args=task_args, kwargs=task_kwargs, *args, **kwargs)  # noqa: B026

    return None
