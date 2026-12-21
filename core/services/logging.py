"""Queue domain-owned service logs through one Celery task."""

import logging
import typing

from django.core.exceptions import ImproperlyConfigured

from core.apps.scheduling.utils import queue_task
from core.services.base import BaseServiceContract
from core.services.registry import service_log_registry
from core.services.tasks import record_service_log_task

LOGGER = logging.getLogger(__name__)


class ServiceLogModelMixin:
    """
    Create ordinary service logs from selected fields in the generic task.

    A model may override this method when an event must update an existing row.
    """

    if typing.TYPE_CHECKING:
        REGISTRY_KEY: str

    @classmethod
    def record_service_log(
        cls, input_data: dict, output: dict, **log_fields: typing.Any
    ) -> typing.Any:
        """
        Insert one service result in the current schema.

        Args:
            input_data (dict): Selected service input fields.
            output (dict): Selected service result fields.
            **log_fields (typing.Any): Additional selected model fields.

        Returns:
            typing.Any: Created log record or identifier.

        """
        values = {**input_data, **output, **log_fields}
        model_fields = {
            name
            for field in cls._meta.concrete_fields
            for name in (field.name, field.attname)
        }
        return cls.objects.create(
            **{name: value for name, value in values.items() if name in model_fields}
        )


def queue_service_log(
    service: str,
    log_key: str | None,
    input_data: "BaseServiceContract",
    output: "BaseServiceContract",
    *,
    idempotency_key: str,
    **log_fields: typing.Any,
) -> None:
    """
    Queue a registered log model's persistence from the service worker.

    Only selected JSON-safe fields should be passed. The caller owns any
    domain-specific redaction before invoking this function.

    Side effects:
        - Publishes ``record_service_log_task`` through ``queue_task``.

    Args:
        log_key (str): Explicit registry key for the destination model.
        input_data (dict): Selected service input fields.
        output (dict): Selected service result fields.
        idempotency_key (str): Stable key for this operation, scoped to the log model key.
        **log_fields (Any): Additional selected domain log fields.

    Raises:
        ImproperlyConfigured: The log key is unregistered.
    """
    if log_key is None:
        LOGGER.warning(f"No log_key passed for service: {service}")
        return

    if service_log_registry.get(log_key) is None:
        raise ImproperlyConfigured(f"Unknown service log key: {log_key!r}")

    if not isinstance(input_data, BaseServiceContract):
        raise RuntimeError("input contract is invalid")

    if not isinstance(output, BaseServiceContract):
        raise RuntimeError("output contract is invalid")

    try:
        queue_task(
            record_service_log_task,
            log_key,
            input_data.to_dict(),
            output.to_dict(),
            log_fields,
            idempotency_key=f"{log_key}:{idempotency_key}",
            on_commit=True,
        )
    except Exception:
        LOGGER.exception("Failed to queue service log for %s", log_key)
