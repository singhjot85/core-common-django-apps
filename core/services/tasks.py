"""
Persist service results through registered domain log models.
"""

from celery import shared_task
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError, transaction

from core.services.registry import service_log_registry


@shared_task(
    name="core.services.tasks.record_service_log_task",
    queue=settings.CELERY_QUEUE_LIGHT,
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def record_service_log_task(
    log_key: str,
    input_data: dict,
    output: dict,
    log_fields: dict,
) -> str:
    """
    Write one service log in the tenant schema carried by Celery.

    Database connection errors retry up to three times. Unknown or invalid
    registrations fail without retrying the service operation.

    Side effects:
        - Inserts or updates one domain log record inside a transaction.

    Args:
        log_key (str): Registered domain log key.
        input_data (dict): Selected service input fields.
        output (dict): Selected service result fields.
        log_fields (dict): Additional selected domain log fields.

    Returns:
        str: Identifier of the recorded log.

    Raises:
        ImproperlyConfigured: The key or registered model is invalid.
        OperationalError: Database write failed; Celery retries it.
    """
    LogModel = service_log_registry.get(log_key)

    if LogModel is None or not callable(getattr(LogModel, "record_service_log", None)):
        raise ImproperlyConfigured(f"Unknown service log key: {log_key!r}")

    with transaction.atomic():
        log = LogModel.record_service_log(input_data, output, **log_fields)

    return str(log.pk) if log else ""
