"""
Idempotent Celery tasks for eager DEK migration and planned key revocation.
"""

import logging
import typing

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

if typing.TYPE_CHECKING:
    from core.apps.security.mixins import EncryptedFieldModelMixin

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
    """
    effective_batch = (
        batch_size if batch_size is not None else app_settings.MIGRATION_BATCH_SIZE
    )
    key_manager = KeyManager()
    rotation_service = KeyRotationService(key_manager=key_manager)

    with schema_context(schema_name):
        model = apps.get_model(model_label)
        migrated_count, last_pk = _migrate_one_batch(
            model=model,
            key_id=key_id,
            batch_size=effective_batch,
            key_manager=key_manager,
            db_alias=db_alias,
        )
        _schedule_follow_up_task(
            model=model,
            schema_name=schema_name,
            key_id=key_id,
            model_label=model_label,
            batch_size=effective_batch,
            db_alias=db_alias,
            last_pk=last_pk,
            retry_attempt=retry_attempt,
            key_manager=key_manager,
            rotation_service=rotation_service,
        )
        return migrated_count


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


def _migrate_one_batch(
    *,
    model: type["EncryptedFieldModelMixin"],
    key_id: str,
    batch_size: int,
    key_manager: KeyManager,
    db_alias: str | None,
) -> tuple[int, str | None]:
    """
    Lock and re-encrypt up to ``batch_size`` rows still referencing ``key_id``.
    """
    with shared_key_lock(using=db_alias):
        primary_key = key_manager.get_primary_key(using=db_alias)
        queryset = model.objects.using(db_alias) if db_alias else model.objects
        rows = list(
            queryset.select_for_update(skip_locked=True)
            .filter(security_key_id=key_id)
            .order_by("pk")[:batch_size]
        )
        last_pk: str | None = None
        for row in rows:
            row.reencrypt_with_key(
                primary_key,
                using=db_alias,
                key_manager=key_manager,
            )
            last_pk = str(row.pk)
        return len(rows), last_pk


def _schedule_follow_up_task(
    *,
    model: type["EncryptedFieldModelMixin"],
    schema_name: str,
    key_id: str,
    model_label: str,
    batch_size: int,
    db_alias: str | None,
    last_pk: str | None,
    retry_attempt: int,
    key_manager: KeyManager,
    rotation_service: KeyRotationService,
) -> None:
    """
    Queue the next batch if rows remain, or queue revocation finalization.
    """
    queryset = model.objects.using(db_alias) if db_alias else model.objects
    has_more = queryset.filter(security_key_id=key_id).exists()
    if has_more:
        if last_pk is not None:
            suffix = last_pk
            next_retry = 0
        else:
            next_retry = retry_attempt + 1
            suffix = f"retry-{next_retry}"
        queue_task(
            MIGRATE_BATCH_TASK_PATH,
            schema_name=schema_name,
            key_id=key_id,
            model_label=model_label,
            batch_size=batch_size,
            db_alias=db_alias,
            retry_attempt=next_retry,
            on_commit=True,
            idempotency_key=f"security-migrate:{schema_name}:{key_id}:{model_label}:{suffix}",
        )
        return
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


__all__ = [
    "finalize_key_revocation_task",
    "migrate_key_batch_task",
]
