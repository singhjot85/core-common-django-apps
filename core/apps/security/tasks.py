"""
Idempotent Celery tasks for eager DEK migration and planned key revocation.
"""

import logging

from celery import shared_task
from django.apps import apps
from django.conf import settings
from django_tenants.utils import schema_context

from core.apps.scheduling.utils import queue_task
from core.apps.security import app_settings
from core.apps.security.locking import shared_key_lock
from core.apps.security.services.key_manager import KeyManager
from core.apps.security.services.rotation import (
    FINALIZE_REVOCATION_TASK_PATH,
    MIGRATE_BATCH_TASK_PATH,
    KeyRotationService,
)

LOGGER = logging.getLogger(__name__)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue=settings.CELERY_QUEUE_HEAVY,
)
def migrate_key_batch_task(
    self,
    schema_name: str,
    key_id: str,
    model_label: str,
    batch_size: int | None = None,
    db_alias: str | None = None,
    retry_attempt: int = 0,
) -> int:
    """
    Migrate one bounded batch of rows from ``key_id`` to the active primary DEK.

    Uses ``shared_key_lock`` and ``select_for_update(skip_locked=True)`` so
    concurrent workers process disjoint batches safely. Re-queues itself when
    more rows remain, or queues ``finalize_key_revocation_task`` once zero live
    references exist across all discovered models.

    Side effects:
    - Re-encrypts up to ``batch_size`` rows and updates their ``security_key`` FK.
    - Queues the next migration batch or revocation finalization task on commit.

    Args:
        schema_name (str): Target PostgreSQL tenant schema name.
        key_id (str): UUID string of the ``REVOKING`` key being drained.
        model_label (str): Django ``app_label.ModelName`` to migrate.
        batch_size (int, optional): Maximum rows processed in this batch.
            Defaults to ``app_settings.MIGRATION_BATCH_SIZE``.
        db_alias (str, optional): Django database alias override.
        retry_attempt (int, optional): Consecutive empty-batch retry counter
            used to generate unique idempotency keys when rows are locked.
            Defaults to 0.

    Returns:
        int: Number of rows migrated in this batch.
    """
    effective_batch = (
        batch_size if batch_size is not None else app_settings.MIGRATION_BATCH_SIZE
    )
    key_manager = KeyManager()
    rotation_service = KeyRotationService(key_manager=key_manager)

    with schema_context(schema_name):
        model = apps.get_model(model_label)
        queryset = model.objects.using(db_alias) if db_alias else model.objects

        with shared_key_lock(using=db_alias):
            primary_key = key_manager.get_primary_key(using=db_alias)
            rows = list(
                queryset.select_for_update(skip_locked=True)
                .filter(security_key_id=key_id)
                .order_by("pk")[:effective_batch]
            )

            last_pk: str | None = None
            for row in rows:
                row.reencrypt_with_key(
                    primary_key,
                    using=db_alias,
                    key_manager=key_manager,
                )
                last_pk = str(row.pk)

        has_more = queryset.filter(security_key_id=key_id).exists()
        if has_more:
            next_retry = 0 if last_pk is not None else retry_attempt + 1
            suffix = last_pk if last_pk is not None else f"retry-{next_retry}"
            queue_task(
                MIGRATE_BATCH_TASK_PATH,
                schema_name=schema_name,
                key_id=key_id,
                model_label=model_label,
                batch_size=effective_batch,
                db_alias=db_alias,
                retry_attempt=next_retry,
                on_commit=True,
                idempotency_key=(
                    f"security-migrate:{schema_name}:{key_id}:{model_label}:{suffix}"
                ),
            )
            return len(rows)

        target_key = key_manager.get_key_by_id(key_id, using=db_alias)
        if not rotation_service.count_live_references(target_key, using=db_alias):
            queue_task(
                FINALIZE_REVOCATION_TASK_PATH,
                schema_name=schema_name,
                key_id=key_id,
                db_alias=db_alias,
                on_commit=True,
                idempotency_key=f"security-finalize:{schema_name}:{key_id}",
            )

        return len(rows)


@shared_task(
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue=settings.CELERY_QUEUE_HEAVY,
)
def finalize_key_revocation_task(
    self,
    schema_name: str,
    key_id: str,
    db_alias: str | None = None,
) -> str:
    """
    Verify zero live references remain and transition ``key_id`` to ``REVOKED``.

    Safe to retry: transitions fail closed if live rows still reference ``key_id``.

    Args:
        schema_name (str): Target PostgreSQL tenant schema name.
        key_id (str): UUID string of the ``REVOKING`` key.
        db_alias (str, optional): Django database alias override.

    Returns:
        str: Final status string (``KeyStatus.REVOKED``).
    """
    with schema_context(schema_name):
        rotation_service = KeyRotationService()
        revoked_key = rotation_service.finalize_revocation(key_id, using=db_alias)
        LOGGER.info(
            "Finalized revocation for SecurityKey v%s in schema '%s'.",
            revoked_key.version,
            schema_name,
        )
        return revoked_key.status


__all__ = [
    "finalize_key_revocation_task",
    "migrate_key_batch_task",
]
