"""
Model mixin, manager, and queryset coordinating encrypted field persistence.

All encryption, lazy key rotation, and eager row migration run inside
``shared_key_lock`` followed by ``select_for_update()`` when migrating so the
global lock order (schema lifecycle lock -> row lock -> update) is preserved.
"""

import typing
from typing import Any

from django.conf import settings
from django.core.exceptions import FieldDoesNotExist
from django.db import models, router
from django.utils.translation import gettext_lazy as _

from core.apps.security.database.fields.base import (
    _CACHE_ATTR,
    _DIRTY_ATTR,
    EncryptedFieldMixin,
)
from core.apps.security.exceptions import (
    SecurityError,
    UnsupportedWriteOperationError,
)
from core.apps.security.locking import shared_key_lock
from core.apps.security.services.key_manager import KeyManager

if typing.TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from core.apps.security.models_abstract import AbstractSecurityKey

_INITIAL_RAW_ATTR = "_encrypted_initial_raw"
_INITIAL_KEY_ATTR = "_encrypted_initial_key_id"

CollectionLike: typing.TypeAlias = typing.Iterable[str]


def get_encrypted_fields(model: type[models.Model]) -> list[EncryptedFieldMixin]:
    """
    Return all concrete ``EncryptedFieldMixin`` fields declared on ``model``.
    """
    return [
        field
        for field in model._meta.get_fields()
        if isinstance(field, EncryptedFieldMixin)
    ]


class EncryptedModelQuerySet(models.QuerySet["EncryptedFieldModelMixin"]):
    """
    QuerySet that rejects bulk write operations bypassing field encryption.
    """

    def update(self, **kwargs: Any) -> int:
        """
        Block bulk ``update()`` calls touching encrypted fields or ``security_key``.
        """
        blocked = _blocked_update_fields(self.model, kwargs.keys())
        if blocked:
            raise UnsupportedWriteOperationError(
                f"QuerySet.update() is not allowed for encrypted fields on "
                f"{self.model._meta.label}: {sorted(blocked)}."
            )
        return super().update(**kwargs)

    def bulk_create(
        self,
        objs: "Iterable[EncryptedFieldModelMixin]",
        *args: Any,
        **kwargs: Any,
    ) -> list["EncryptedFieldModelMixin"]:
        """
        Block ``bulk_create()`` on models declaring encrypted fields.
        """
        if get_encrypted_fields(self.model):
            raise UnsupportedWriteOperationError(
                f"bulk_create() is not allowed on {self.model._meta.label} "
                "because it bypasses field encryption and key assignment."
            )
        return super().bulk_create(objs, *args, **kwargs)

    def bulk_update(
        self,
        objs: "Iterable[EncryptedFieldModelMixin]",
        fields: "Sequence[str]",
        *args: Any,
        **kwargs: Any,
    ) -> int:
        """
        Block ``bulk_update()`` calls touching encrypted fields or ``security_key``.
        """
        blocked = _blocked_update_fields(self.model, fields)
        if blocked:
            raise UnsupportedWriteOperationError(
                f"bulk_update() is not allowed for encrypted fields on "
                f"{self.model._meta.label}: {sorted(blocked)}."
            )
        return super().bulk_update(objs, fields, *args, **kwargs)


class EncryptedModelManager(models.Manager["EncryptedFieldModelMixin"]):
    """
    Manager returning ``EncryptedModelQuerySet`` to guard against unsafe bulk writes.
    """

    def get_queryset(self) -> EncryptedModelQuerySet:
        """
        Return the encrypted-field-aware queryset for this model.
        """
        return EncryptedModelQuerySet(self.model, using=self._db)


class EncryptedFieldModelMixin(models.Model):
    """
    Abstract mixin adding ``security_key`` FK and atomic encrypted save/rotation.

    Relations:
        security_key (ForeignKey): Schema-local ``SecurityKey`` (``on_delete=PROTECT``)
            protecting every encrypted field on this row.
    """

    security_key = models.ForeignKey(
        settings.SECURITY_SECURITY_KEY_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        editable=False,
        verbose_name=_("Security Key"),
        help_text=_("Schema-local DEK protecting encrypted fields on this row."),
    )

    objects: EncryptedModelManager = EncryptedModelManager()

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        """
        Encrypt fields atomically under ``shared_key_lock``, lazily rotating if stale.
        """
        encrypted_fields = get_encrypted_fields(self.__class__)
        if not encrypted_fields:
            super().save(*args, **kwargs)
            return

        using = (
            kwargs.get("using")
            or self._state.db
            or router.db_for_write(self.__class__, instance=self)
        )
        manager = KeyManager()

        with shared_key_lock(using=using):
            primary_key = manager.get_primary_key(using=using)

            if self._state.adding:
                self._save_new_instance(
                    encrypted_fields, primary_key, manager, using, args, kwargs
                )
            elif self.security_key_id == primary_key.pk:
                self._save_with_current_key(
                    encrypted_fields, primary_key, manager, using, args, kwargs
                )
            else:
                self._save_with_migration(
                    encrypted_fields, primary_key, manager, using, args, kwargs
                )

    @classmethod
    def from_db(
        cls,
        db: str | None,
        field_names: "CollectionLike",
        values: "Sequence[Any]",
    ) -> "EncryptedFieldModelMixin":
        """
        Snapshot loaded raw ciphertext and ``security_key_id`` for conflict checks.
        """
        instance = super().from_db(db, field_names, values)
        instance.__dict__[_DIRTY_ATTR] = set()
        instance.__dict__[_CACHE_ATTR] = {}
        instance._snapshot_encrypted_state(loaded_only=set(field_names))
        return instance

    def refresh_from_db(
        self,
        using: str | None = None,
        fields: "Iterable[str] | None" = None,
        from_queryset: models.QuerySet | None = None,
    ) -> None:
        """
        Reload DB values and synchronize dirty/cache/conflict snapshots.
        """
        super().refresh_from_db(using=using, fields=fields, from_queryset=from_queryset)

        refreshed = set(fields) if fields is not None else None
        dirty: set[str] = self.__dict__.setdefault(_DIRTY_ATTR, set())
        cache: dict[str, Any] = self.__dict__.setdefault(_CACHE_ATTR, {})

        if refreshed is None:
            dirty.clear()
            cache.clear()
            self._snapshot_encrypted_state()
            return

        for field in get_encrypted_fields(self.__class__):
            if field.name in refreshed or field.attname in refreshed:
                dirty.discard(field.name)
                cache.pop(field.attname, None)

        self._snapshot_encrypted_state(update_only=refreshed)

    def reencrypt_with_key(
        self,
        target_key: "AbstractSecurityKey",
        *,
        using: str | None = None,
        key_manager: KeyManager | None = None,
    ) -> None:
        """
        Re-encrypt all encrypted fields on this locked row using ``target_key``.

        Caller must hold ``shared_key_lock`` and a row lock (``select_for_update``).
        """
        manager = key_manager if key_manager is not None else KeyManager()
        db_alias = (
            using
            or self._state.db
            or router.db_for_write(self.__class__, instance=self)
        )
        encrypted_fields = get_encrypted_fields(self.__class__)
        old_key = _resolve_optional_key(self.security_key_id, manager, db_alias)

        for field in encrypted_fields:
            raw = self.__dict__.get(field.attname)
            plaintext = _decrypt_if_needed(field, raw, self, old_key, manager, db_alias)
            self.__dict__[field.attname] = field.encrypt_value(
                plaintext,
                instance=self,
                key=target_key,
                using=db_alias,
                key_manager=manager,
            )

        self.security_key = target_key
        update_fields = [field.name for field in encrypted_fields] + ["security_key"]
        if _has_field(self.__class__, "modified"):
            update_fields.append("modified")

        super().save(using=db_alias, update_fields=update_fields)
        self._reset_local_state()

    def _save_new_instance(
        self,
        encrypted_fields: list[EncryptedFieldMixin],
        primary_key: "AbstractSecurityKey",
        manager: KeyManager,
        using: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        """
        Assign the active primary key (if unset) and encrypt all fields before insert.
        """
        target_key = primary_key
        if self.security_key_id is not None and self.security_key_id != primary_key.pk:
            target_key = manager.get_key_by_id(self.security_key_id, using=using)
            manager.validate_key_usage(target_key, for_encrypt=True)

        self.security_key = target_key

        for field in encrypted_fields:
            raw = self.__dict__.get(field.attname)
            self.__dict__[field.attname] = field.encrypt_value(
                raw,
                instance=self,
                key=target_key,
                using=using,
                key_manager=manager,
            )

        super().save(*args, **kwargs)
        self._reset_local_state()

    def _save_with_current_key(
        self,
        encrypted_fields: list[EncryptedFieldMixin],
        primary_key: "AbstractSecurityKey",
        manager: KeyManager,
        using: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        """
        Encrypt only dirty encrypted fields when already on the current primary key.
        """
        update_fields = kwargs.get("update_fields")
        allowed = set(update_fields) if update_fields is not None else None
        dirty: set[str] = self.__dict__.get(_DIRTY_ATTR, set())
        cache: dict[str, Any] = self.__dict__.get(_CACHE_ATTR, {})
        processed: set[str] = set()

        for field in encrypted_fields:
            if field.name not in dirty:
                continue
            if allowed is not None and (
                field.name not in allowed and field.attname not in allowed
            ):
                continue

            raw = self.__dict__.get(field.attname)
            self.__dict__[field.attname] = field.encrypt_value(
                raw,
                instance=self,
                key=primary_key,
                using=using,
                key_manager=manager,
            )
            processed.add(field.name)

        super().save(*args, **kwargs)

        if allowed is None:
            self._reset_local_state()
            return

        dirty.difference_update(processed)
        for field in encrypted_fields:
            if field.name in processed:
                cache.pop(field.attname, None)

        self._snapshot_encrypted_state(update_only=allowed)

    def _save_with_migration(
        self,
        encrypted_fields: list[EncryptedFieldMixin],
        primary_key: "AbstractSecurityKey",
        manager: KeyManager,
        using: str,
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
    ) -> None:
        """
        Lock the persisted row, detect conflicts, and re-encrypt all fields to primary.
        """
        db_row = self.__class__.objects.using(using).select_for_update().get(pk=self.pk)
        self._check_concurrent_conflict(db_row, encrypted_fields)

        dirty: set[str] = self.__dict__.get(_DIRTY_ATTR, set())
        old_key = _resolve_optional_key(db_row.security_key_id, manager, using)

        for field in encrypted_fields:
            source = (
                self.__dict__.get(field.attname)
                if field.name in dirty
                else db_row.__dict__.get(field.attname)
            )
            plaintext = _decrypt_if_needed(field, source, self, old_key, manager, using)
            self.__dict__[field.attname] = field.encrypt_value(
                plaintext,
                instance=self,
                key=primary_key,
                using=using,
                key_manager=manager,
            )

        self.security_key = primary_key
        _expand_update_fields(kwargs, encrypted_fields)

        super().save(*args, **kwargs)
        self._reset_local_state()

    def _reset_local_state(self) -> None:
        """
        Clear dirty tracking and plaintext cache, then snapshot persisted state.
        """
        self.__dict__[_DIRTY_ATTR] = set()
        self.__dict__[_CACHE_ATTR] = {}
        self._snapshot_encrypted_state()

    def _check_concurrent_conflict(
        self,
        db_row: "EncryptedFieldModelMixin",
        encrypted_fields: list[EncryptedFieldMixin],
    ) -> None:
        """
        Raise ``SecurityError`` if another writer changed the row key or ciphertext.
        """
        initial_key = self.__dict__.get(_INITIAL_KEY_ATTR)
        if initial_key is not None and db_row.security_key_id != initial_key:
            raise SecurityError(
                f"Concurrent key rotation write detected on {self._meta.label} "
                f"(pk={self.pk}). Reload the instance and retry."
            )

        initial_raw: dict[str, Any] = self.__dict__.get(_INITIAL_RAW_ATTR, {})
        dirty: set[str] = self.__dict__.get(_DIRTY_ATTR, set())

        for field in encrypted_fields:
            if field.name in dirty or field.attname not in initial_raw:
                continue
            if db_row.__dict__.get(field.attname) != initial_raw[field.attname]:
                raise SecurityError(
                    f"Concurrent modification detected on encrypted field "
                    f"'{field.name}' of {self._meta.label} (pk={self.pk})."
                )

    def _snapshot_encrypted_state(
        self,
        *,
        loaded_only: set[str] | None = None,
        update_only: set[str] | None = None,
    ) -> None:
        """
        Capture current ``security_key_id`` and raw ciphertext values for conflict checks.
        """
        raw_snapshot: dict[str, Any] = (
            {}
            if update_only is None
            else dict(self.__dict__.get(_INITIAL_RAW_ATTR, {}))
        )

        for field in get_encrypted_fields(self.__class__):
            if loaded_only is not None and field.attname not in loaded_only:
                continue
            if update_only is not None and (
                field.name not in update_only and field.attname not in update_only
            ):
                continue
            if field.attname in self.__dict__:
                raw_snapshot[field.attname] = self.__dict__[field.attname]

        self.__dict__[_INITIAL_RAW_ATTR] = raw_snapshot
        if (
            loaded_only is None
            or "security_key_id" in loaded_only
            or "security_key" in loaded_only
        ):
            self.__dict__[_INITIAL_KEY_ATTR] = self.security_key_id


def _blocked_update_fields(
    model: type[models.Model],
    field_names: "Iterable[str]",
) -> set[str]:
    """
    Return the subset of ``field_names`` that are encrypted fields or ``security_key``.
    """
    protected = {"security_key", "security_key_id"}
    for field in get_encrypted_fields(model):
        protected.add(field.name)
        protected.add(field.attname)
    return {name for name in field_names if name in protected}


def _resolve_optional_key(
    key_id: Any,
    manager: KeyManager,
    using: str,
) -> "AbstractSecurityKey | None":
    """
    Fetch ``SecurityKey`` when ``key_id`` is present, else return ``None``.
    """
    if key_id is None:
        return None
    return manager.get_key_by_id(key_id, using=using)


def _decrypt_if_needed(
    field: EncryptedFieldMixin,
    value: Any,
    instance: models.Model,
    key: "AbstractSecurityKey | None",
    manager: KeyManager,
    using: str,
) -> Any:
    """
    Decrypt ``value`` when it contains ciphertext; pass plaintext through untouched.
    """
    if value is None or not field.contains_encrypted_value(value):
        return value

    if key is None:
        raise SecurityError(
            f"Cannot decrypt field '{field.name}' on {instance._meta.label} "
            "without a security_key."
        )

    return field.decrypt_value(
        value,
        instance=instance,
        key=key,
        using=using,
        key_manager=manager,
    )


def _expand_update_fields(
    kwargs: dict[str, Any],
    encrypted_fields: list[EncryptedFieldMixin],
) -> None:
    """
    Expand caller ``update_fields`` to include every encrypted field and ``security_key``.
    """
    if "update_fields" not in kwargs or kwargs["update_fields"] is None:
        return

    expanded = set(kwargs["update_fields"])
    expanded.add("security_key")
    for field in encrypted_fields:
        expanded.add(field.name)

    kwargs["update_fields"] = list(expanded)


def _has_field(model: type[models.Model], field_name: str) -> bool:
    """
    Return True when ``model`` defines a concrete field named ``field_name``.
    """
    try:
        model._meta.get_field(field_name)
    except FieldDoesNotExist:
        return False
    return True


__all__ = [
    "EncryptedFieldModelMixin",
    "EncryptedModelManager",
    "EncryptedModelQuerySet",
    "get_encrypted_fields",
]
