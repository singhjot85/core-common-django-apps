"""
Resolve Celery tasks and configure their publication from the scheduling app.
"""

import json
import typing
import uuid
from hashlib import sha256
from importlib import import_module

from celery.contrib.django.task import DjangoTask
from django.core.cache import cache
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from core.apps.scheduling import app_settings
from core.apps.scheduling.error_codes import ERROR_CODES
from core.libraries.swappable_settings import CoreException

if typing.TYPE_CHECKING:
    from celery.result import AsyncResult


def import_task(task_path: str) -> DjangoTask:
    """
    Return the ``DjangoTask`` exported by a dotted module path.

    Args:
        task_path (str): Module path followed by the task attribute name.

    Returns:
        DjangoTask: The task found at that path.

    Raises:
        CoreException: ``SCH001`` if the path cannot be resolved or the
            exported object is not a ``DjangoTask``.
    """
    try:
        module_path, task_name = task_path.rsplit(".", 1)
        task = getattr(import_module(module_path), task_name)
    except (ImportError, AttributeError, ValueError) as exc:
        raise CoreException(ERROR_CODES.SCH001) from exc

    if not isinstance(task, DjangoTask):
        raise CoreException(ERROR_CODES.SCH001)
    return task


class TaskConfig:
    """
    Hold cache guard and Celery publication settings for a task.

    Short-term guarding uses the current schema, task name, and either a
    caller key or serialized task arguments. Long-term and permanent modes
    are declared but rejected by ``validate``.
    """

    # Idempotency flags
    short_term: bool = True
    long_term: bool = False
    permanent: bool = False

    # Default task-queue options
    on_commit: bool = False
    ignore_results: bool = True
    idempotency_key: str = None
    queue: str = None

    idempotency_timeout: int = app_settings.TASK_IDEMPOTENCY_TIMEOUT

    @classmethod
    def get_default_config(cls, **overrides) -> "TaskConfig":
        """
        Construct a config from class defaults and caller overrides.

        Args:
            **overrides (dict): Config fields to override.

        Returns:
            TaskConfig: Config with supported fields and modes validated.

        Raises:
            CoreException: ``SCH002`` for unknown fields or a bad timeout;
                ``SCH003`` for an unavailable mode; ``SCH004`` for a bad key.
        """
        config = cls(**overrides)
        return config

    def __init__(self, **overrides):
        """
        Initialize instance overrides for supported publication fields.

        Unknown fields fail before any attributes are changed.

        Args:
            **overrides (dict): Requested config field overrides.

        Raises:
            CoreException: ``SCH002`` if a field is not supported.
        """
        supported = {
            "short_term",
            "long_term",
            "permanent",
            "on_commit",
            "ignore_results",
            "idempotency_key",
            "queue",
            "idempotency_timeout",
        }
        for key, value in overrides.items():
            if key in supported:
                setattr(self, key, value)

    def _build_cache_key(self, task, task_args, task_kwargs) -> str:
        """
        Return a schema-scoped hash for a task publication request.

        When no key was supplied, serialize the body arguments for this call.
        Reusing a config with different arguments produces a different key.

        Args:
            task (DjangoTask): Task whose name is included in the key.
            task_args (tuple): Positional task body arguments.
            task_kwargs (dict): Keyword task body arguments.

        Returns:
            str: Cache key containing a SHA-256 digest.

        Raises:
            CoreException: ``SCH005`` if body arguments cannot be serialized.
        """
        key = self.idempotency_key
        if key is None:
            try:
                key = json.dumps(
                    [task_args, task_kwargs],
                    cls=DjangoJSONEncoder,
                    sort_keys=True,
                    separators=(",", ":"),
                )
            except (TypeError, ValueError) as exc:
                raise CoreException(ERROR_CODES.SCH005) from exc

        key_material = json.dumps([connection.schema_name, task.name, key])
        return f"task-idempotency:{sha256(key_material.encode()).hexdigest()}"

    def _reserve_in_cache(self, cache_key):
        """
        Reserve a publication key for the configured cache window.

        An existing reservation returns ``None``. Cache failures and a
        missing reservation after a failed add raise ``SCH006``.

        Side effects:
            - Adds a UUID reservation to the cache when the key is free.

        Args:
            cache_key (str): Key to reserve.

        Returns:
            str | None: Reservation UUID, or ``None`` if already reserved.

        Raises:
            CoreException: ``SCH006`` if cache access fails or a failed add
                has no reservation to read.
        """
        reservation = str(uuid.uuid4())
        try:
            reserved = cache.add(
                cache_key, reservation, timeout=self.idempotency_timeout
            )
            if not reserved:
                if (reservation := cache.get(cache_key)) is None:
                    raise CoreException(ERROR_CODES.SCH006)
                return None
        except CoreException:
            raise
        except Exception as exc:
            raise CoreException(ERROR_CODES.SCH006) from exc

        return reservation

    def _update_from_config(self, dispatch_options: dict):
        """
        Set this config's queue and result policy on Celery options.

        Side effects:
            - Mutates ``dispatch_options`` in place. A configured queue
              replaces the caller's queue; result policy always wins.

        Args:
            dispatch_options (dict): Options passed to Celery publication.
        """
        dispatch_options.update(
            {"queue": self.queue, "ignore_result": self.ignore_results}
        )

    def validate(
        self, options: dict, task: typing.Union[str, DjangoTask, None] = None
    ) -> None:
        """
        Reject unavailable guard modes, invalid timeouts, and invalid tasks.

        Args:
            task (str | DjangoTask | None, optional): Dotted task path or task
                object. ``None`` checks only config fields.

        Raises:
            CoreException: ``SCH003`` for long-term or permanent guarding;
                ``SCH002`` for an invalid short-term timeout; ``SCH004`` for
                an invalid key; ``SCH001`` for an invalid task.
        """
        if self.long_term or self.permanent:
            raise CoreException(ERROR_CODES.SCH003)

        if self.short_term and (
            type(self.idempotency_timeout) is not int or self.idempotency_timeout <= 0
        ):
            raise CoreException(ERROR_CODES.SCH002)

        if self.idempotency_key is not None and (
            not isinstance(self.idempotency_key, str) or not self.idempotency_key
        ):
            raise CoreException(ERROR_CODES.SCH004)

        if options is not None and not isinstance(options, dict):
            raise CoreException(ERROR_CODES.SCH004)

        if task is None:
            raise CoreException(ERROR_CODES.SCH001)

        if task is not None and not isinstance(task, (str, DjangoTask)):
            raise CoreException(ERROR_CODES.SCH001)

    def queue_task(
        self,
        task: str | DjangoTask,
        *task_args,
        options: dict,
        **task_kwargs,
    ) -> typing.Optional["AsyncResult"]:
        """
        Register or publish a task with the configured cache guard.

        With ``on_commit`` enabled, publication runs after the transaction
        commits. An immediate call returns Celery's result or ``None`` when a
        matching key is already reserved.

        Side effects:
            - Registers a transaction callback or calls Celery ``apply_async``.
            - Reserves a cache key when short-term guarding is enabled; on
              publication failure, deletes a reservation owned by this call.

        Args:
            task (str | DjangoTask): Task object or dotted task path.
            *task_args (tuple): Positional task body arguments.
            options (dict): Celery publication options.
            **task_kwargs (dict): Keyword task body arguments.

        Returns:
            AsyncResult | None: Celery result for immediate publication, or
                ``None`` when publication is deferred.

        Raises:
            CoreException: Task, mode, timeout, serialization, or cache
                validation fails with ``SCH001``, ``SCH002``, ``SCH003``,
                ``SCH004``, ``SCH005``, or ``SCH006``.
            Exception: Celery publication fails; the original error propagates.
        """
        self.validate(task=task, options=options)
        task = import_task(task) if isinstance(task, str) else task

        dispatch_options = dict(options or {})
        self._update_from_config(dispatch_options)

        cache_key = None
        if self.short_term:
            cache_key = self._build_cache_key(task, task_args, task_kwargs)

        def publish():
            """
            Publish through Celery and release this call's key on failure.

            An existing cache reservation prevents repeat publication.
            """
            if cache_key is None:
                return task.apply_async(
                    args=task_args, kwargs=task_kwargs, **dispatch_options
                )

            if (reservation := self._reserve_in_cache(cache_key)) is None:
                return None

            try:
                return task.apply_async(
                    args=task_args, kwargs=task_kwargs, **dispatch_options
                )
            except Exception:
                if cache.get(cache_key) == reservation:
                    cache.delete(cache_key)
                raise

        if self.on_commit:
            transaction.on_commit(publish)
            return None

        return publish()


def queue_task(
    task: str | DjangoTask,
    *args,
    on_commit: bool | None = None,
    ignore_results: bool | None = None,
    idempotency_key: str | None = None,
    task_config: TaskConfig | None = None,
    options: dict | None = None,
    **kwargs,
) -> typing.Optional["AsyncResult"]:
    """
    Pass a task request to a supplied or newly built ``TaskConfig``.

    Caller overrides apply to a copy of a supplied config, preserving it for
    later calls.

    Side effects:
        - Registers a commit callback or publishes through Celery.
        - May add or remove a cache reservation.

    Args:
        task (str | DjangoTask): Task object or dotted task path.
        *args (tuple): Positional task body arguments.
        on_commit (bool | None, optional): Requested commit policy.
            Defaults to ``None``.
        ignore_results (bool | None, optional): Requested result policy.
            Defaults to ``None``.
        idempotency_key (str | None, optional): Caller publication key.
            Defaults to ``None``.
        task_config (TaskConfig | None, optional): Existing config to use.
            Defaults to ``None``.
        options (dict | None, optional): Celery publication options.
            Defaults to ``None``.
        **kwargs (dict): Keyword task body arguments.

    Returns:
        AsyncResult | None: Result from immediate publication, or ``None``
            when publication is deferred.

    Raises:
        CoreException: ``SCH002`` if ``task_config`` has the wrong type.
        TypeError: With no supplied config, ``options=None`` cannot be
            expanded, or config validation lacks a task argument; with a
            supplied config, ``options`` is passed positionally despite being
            keyword-only on ``TaskConfig.queue_task``.
    """
    options = options or {}
    if task_config is None:
        task_config = TaskConfig.get_default_config(
            on_commit=on_commit,
            ignore_results=ignore_results,
            idempotency_key=idempotency_key,
            **options,
        )

    elif not isinstance(task_config, TaskConfig):
        raise CoreException(ERROR_CODES.SCH002)

    return task_config.queue_task(
        task,
        *args,
        options=options,
        **kwargs,
    )
