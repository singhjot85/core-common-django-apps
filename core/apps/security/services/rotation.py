"""
Key rotation, model discovery, and planned revocation orchestration service.
"""

import typing

from django.apps import apps
from django.core.exceptions import FieldDoesNotExist
from django.db import models
from django.utils import timezone

from core.apps.scheduling.utils import queue_task
from core.apps.security import app_settings, get_security_key_model
from core.apps.security.constants import KeyStatus
from core.apps.security.exceptions import (
    KeyNotFoundError,
    KeyRevocationBlockedError,
)
from core.apps.security.locking import exclusive_key_lock, get_schema_and_alias
from core.apps.security.services.key_manager import KeyManager

if typing.TYPE_CHECKING:
    from uuid import UUID

    from core.apps.security.models_abstract import AbstractSecurityKey

MIGRATE_BATCH_TASK_PATH = "core.apps.security.tasks.migrate_key_batch_task"
FINALIZE_REVOCATION_TASK_PATH = "core.apps.security.tasks.finalize_key_revocation_task"


class KeyRotationService:
    """
    Coordinate schema-local DEK rotation, dependency discovery, and revocation.

    All lifecycle transitions acquire ``exclusive_key_lock()`` first, which opens
    a ``transaction.atomic`` block and holds a PostgreSQL advisory lock before
    row-locking the target ``SecurityKey`` with ``select_for_update()``.
    """

    def __init__(self, key_manager: KeyManager | None = None) -> None:
        """
        Initialize the service with an optional custom ``KeyManager``.

        Args:
            key_manager (KeyManager, optional): Manager used for key creation
                and cache invalidation. Defaults to a new ``KeyManager()``.
        """
        self._key_manager = key_manager if key_manager is not None else KeyManager()

    def rotate_primary_key(
        self,
        algorithm: str | None = None,
        using: str | None = None,
    ) -> tuple["AbstractSecurityKey", "AbstractSecurityKey"]:
        """
        Retire the current primary key and atomically promote a new ``ACTIVE`` key.

        Runs inside ``exclusive_key_lock()``, which opens a ``transaction.atomic``
        block and acquires ``pg_advisory_xact_lock`` for the active schema before
        locking the current primary row with ``select_for_update()``.

        Side effects:
        - Marks the old primary ``RETIRED`` and clears ``is_primary``.
        - Inserts a new ``ACTIVE`` primary ``SecurityKey`` row.
        - Schedules process-local cache invalidation via ``transaction.on_commit``.

        Args:
            algorithm (str, optional): Algorithm for the replacement DEK.
                Defaults to ``app_settings.DEFAULT_ALGORITHM``.
            using (str, optional): Database alias override.

        Returns:
            tuple[AbstractSecurityKey, AbstractSecurityKey]: ``(new_primary, old_retired)``.

        Raises:
            KeyNotFoundError: No ``ACTIVE`` primary key exists in this schema.
            InvalidKeyTransitionError: Old key cannot transition to ``RETIRED``.
        """
        with exclusive_key_lock(using=using):
            db_alias, _ = get_schema_and_alias(using)

            old_primary = self._get_active_primary_for_update(db_alias)
            self._mark_key_status(
                old_primary,
                KeyStatus.RETIRED,
                db_alias=db_alias,
                timestamp_field="retired_at",
            )

            new_primary = self._key_manager.create_replacement_primary(
                algorithm=algorithm,
                db_alias=db_alias,
            )

            self._key_manager.schedule_key_invalidation(old_primary.pk, using=db_alias)
            return new_primary, old_primary

    def begin_revocation(
        self,
        key_id: "UUID | str",
        *,
        replace_primary: bool = True,
        using: str | None = None,
    ) -> "AbstractSecurityKey":
        """
        Transition a key to ``REVOKING``, rotating a replacement primary if active.

        Runs inside ``exclusive_key_lock()``, which opens a ``transaction.atomic``
        block and acquires ``pg_advisory_xact_lock`` for the schema before
        locking the target row with ``select_for_update()``.

        Side effects:
        - Updates target ``SecurityKey`` status to ``REVOKING``.
        - Inserts a new ``ACTIVE`` primary when revoking the current primary.
        - Schedules process-local cache invalidation via ``transaction.on_commit``.

        Args:
            key_id (UUID | str): Primary key of the ``SecurityKey`` to revoke.
            replace_primary (bool, optional): Allow rotating a new primary when
                ``key_id`` is currently ``ACTIVE``. Defaults to True.
            using (str, optional): Database alias override.

        Returns:
            AbstractSecurityKey: The updated key now in ``REVOKING`` state.

        Raises:
            KeyNotFoundError: Target key does not exist in this schema.
            KeyRevocationBlockedError: No replacement primary is allowed or exists.
            InvalidKeyTransitionError: Current status cannot move to ``REVOKING``.
        """
        with exclusive_key_lock(using=using):
            db_alias, _ = get_schema_and_alias(using)

            target = self._get_key_for_update(key_id, db_alias)
            target.validate_transition(KeyStatus.REVOKING)

            if target.status == KeyStatus.ACTIVE:
                if not replace_primary:
                    raise KeyRevocationBlockedError(
                        "Cannot revoke ACTIVE primary key without replace_primary=True."
                    )
                self._retire_and_replace_for_revocation(target, db_alias)
            else:
                self._ensure_other_primary_exists(target, db_alias)
                self._mark_key_status(
                    target,
                    KeyStatus.REVOKING,
                    db_alias=db_alias,
                    timestamp_field="retired_at",
                    preserve_existing_timestamp=True,
                )

            self._key_manager.schedule_key_invalidation(target.pk, using=db_alias)
            return target

    def discover_encrypted_models(self) -> list[type[models.Model]]:
        """
        Discover all installed concrete models holding a FK to ``SecurityKey``.

        Returns:
            list[type[models.Model]]: Concrete Django models referencing ``SecurityKey``.
        """
        security_key_model = get_security_key_model()
        return [
            model
            for model in apps.get_models()
            if _references_security_key(model, security_key_model)
        ]

    def count_live_references(
        self,
        key: "AbstractSecurityKey",
        using: str | None = None,
    ) -> dict[str, int]:
        """
        Return a mapping of ``app_label.ModelName -> row_count`` referencing ``key``.

        Args:
            key (AbstractSecurityKey): Key being audited for remaining rows.
            using (str, optional): Database alias override.

        Returns:
            dict[str, int]: Model labels with at least one row pointing at ``key``.
        """
        db_alias, _ = get_schema_and_alias(using)
        counts: dict[str, int] = {}

        for model in self.discover_encrypted_models():
            count = model.objects.using(db_alias).filter(security_key_id=key.pk).count()
            if count > 0:
                counts[model._meta.label] = count

        return counts

    def finalize_revocation(
        self,
        key_id: "UUID | str",
        using: str | None = None,
    ) -> "AbstractSecurityKey":
        """
        Mark a ``REVOKING`` key ``REVOKED`` once zero live rows reference it.

        Runs inside ``exclusive_key_lock()``, which opens a ``transaction.atomic``
        block and acquires ``pg_advisory_xact_lock`` for the schema before
        locking the target row with ``select_for_update()``.

        Side effects:
        - Updates target ``SecurityKey`` status to ``REVOKED`` and sets ``revoked_at``.
        - Schedules process-local cache invalidation via ``transaction.on_commit``.

        Args:
            key_id (UUID | str): Primary key of the ``REVOKING`` key.
            using (str, optional): Database alias override.

        Returns:
            AbstractSecurityKey: The finalized ``REVOKED`` key instance.

        Raises:
            KeyNotFoundError: Target key does not exist in this schema.
            InvalidKeyTransitionError: Target key is not in ``REVOKING`` state.
            KeyRevocationBlockedError: One or more live rows still reference ``key_id``.
        """
        with exclusive_key_lock(using=using):
            db_alias, _ = get_schema_and_alias(using)

            target = self._get_key_for_update(key_id, db_alias)
            target.validate_transition(KeyStatus.REVOKED)

            remaining = self.count_live_references(target, using=db_alias)
            if remaining:
                raise KeyRevocationBlockedError(
                    f"Cannot finalize revocation for SecurityKey v{target.version}; "
                    f"live references remain: {remaining}."
                )

            self._mark_key_status(
                target,
                KeyStatus.REVOKED,
                db_alias=db_alias,
                timestamp_field="revoked_at",
            )

            self._key_manager.schedule_key_invalidation(target.pk, using=db_alias)
            return target

    def queue_revocation_tasks(
        self,
        key_id: "UUID | str",
        *,
        batch_size: int | None = None,
        using: str | None = None,
    ) -> list[str]:
        """
        Dispatch idempotent Celery migration tasks per discovered model after commit.

        Args:
            key_id (UUID | str): Key currently in ``REVOKING`` state.
            batch_size (int, optional): Rows processed per task batch. Defaults
                to ``app_settings.MIGRATION_BATCH_SIZE``.
            using (str, optional): Database alias override.

        Returns:
            list[str]: Model labels queued for migration (empty if none exist,
                in which case ``finalize_key_revocation_task`` is queued directly).
        """
        db_alias, schema_name = get_schema_and_alias(using)
        effective_batch = (
            batch_size if batch_size is not None else app_settings.MIGRATION_BATCH_SIZE
        )

        queued_models: list[str] = []
        for model in self.discover_encrypted_models():
            label = model._meta.label
            queue_task(
                MIGRATE_BATCH_TASK_PATH,
                schema_name=schema_name,
                key_id=str(key_id),
                model_label=label,
                batch_size=effective_batch,
                db_alias=db_alias,
                on_commit=True,
                idempotency_key=f"security-migrate:{schema_name}:{key_id}:{label}",
            )
            queued_models.append(label)

        if not queued_models:
            queue_task(
                FINALIZE_REVOCATION_TASK_PATH,
                schema_name=schema_name,
                key_id=str(key_id),
                db_alias=db_alias,
                on_commit=True,
                idempotency_key=f"security-finalize:{schema_name}:{key_id}",
            )

        return queued_models

    def _mark_key_status(
        self,
        key: "AbstractSecurityKey",
        new_status: str,
        *,
        db_alias: str,
        timestamp_field: str,
        preserve_existing_timestamp: bool = False,
    ) -> None:
        """
        Transition ``key`` to ``new_status``, clear ``is_primary``, and persist.
        """
        key.validate_transition(new_status)
        key.status = new_status
        key.is_primary = False

        if not preserve_existing_timestamp or getattr(key, timestamp_field) is None:
            setattr(key, timestamp_field, timezone.now())

        key.save(
            using=db_alias,
            update_fields=["status", "is_primary", timestamp_field, "modified"],
        )

    def _get_active_primary_for_update(self, db_alias: str) -> "AbstractSecurityKey":
        """
        Lock and return the current ``ACTIVE`` primary key inside an exclusive lock.
        """
        security_key_model = get_security_key_model()
        key = (
            security_key_model.objects.using(db_alias)
            .select_for_update()
            .filter(status=KeyStatus.ACTIVE, is_primary=True)
            .first()
        )

        if key is None:
            raise KeyNotFoundError(
                "No ACTIVE primary SecurityKey exists in the current schema."
            )

        return key

    def _get_key_for_update(
        self,
        key_id: "UUID | str",
        db_alias: str,
    ) -> "AbstractSecurityKey":
        """
        Lock and return the target ``SecurityKey`` inside an exclusive lock.
        """
        security_key_model = get_security_key_model()
        key = (
            security_key_model.objects.using(db_alias)
            .select_for_update()
            .filter(pk=key_id)
            .first()
        )

        if key is None:
            raise KeyNotFoundError(
                f"SecurityKey '{key_id}' not found in the current schema."
            )

        return key

    def _retire_and_replace_for_revocation(
        self,
        target: "AbstractSecurityKey",
        db_alias: str,
    ) -> "AbstractSecurityKey":
        """
        Mark an active primary ``REVOKING`` and insert its replacement primary.
        """
        self._mark_key_status(
            target,
            KeyStatus.REVOKING,
            db_alias=db_alias,
            timestamp_field="retired_at",
        )
        return self._key_manager.create_replacement_primary(db_alias=db_alias)

    def _ensure_other_primary_exists(
        self,
        target: "AbstractSecurityKey",
        db_alias: str,
    ) -> None:
        """
        Require another ``ACTIVE`` primary key to exist before revoking a non-active key.
        """
        security_key_model = get_security_key_model()
        has_primary = (
            security_key_model.objects.using(db_alias)
            .filter(status=KeyStatus.ACTIVE, is_primary=True)
            .exclude(pk=target.pk)
            .exists()
        )

        if not has_primary:
            raise KeyRevocationBlockedError(
                "Another ACTIVE primary SecurityKey must exist before revocation."
            )


def _references_security_key(
    model: type[models.Model],
    security_key_model: type[models.Model],
) -> bool:
    """
    Return True when ``model`` declares a ForeignKey named ``security_key`` to ``SecurityKey``.
    """
    try:
        field = model._meta.get_field("security_key")
    except FieldDoesNotExist:
        return False

    return (
        isinstance(field, models.ForeignKey)
        and field.remote_field.model is security_key_model
    )
