"""
Schema-scoped Data Encryption Key resolution, provisioning, and caching service.
"""

import os
import typing

from django.db import transaction

from core.apps.security import app_settings, get_security_key_model
from core.apps.security.cache import CacheKey, KeyCache
from core.apps.security.constants import DEK_BYTES, KeyStatus
from core.apps.security.exceptions import (
    KeyNotActiveError,
    KeyNotFoundError,
    KeyRevokedError,
)
from core.apps.security.locking import exclusive_key_lock, get_schema_and_alias
from core.apps.security.services.encryption import EncryptionService
from core.apps.security.utils import get_key_provider

if typing.TYPE_CHECKING:
    from uuid import UUID

    from core.apps.security.models_abstract import AbstractSecurityKey

default_key_cache = KeyCache(
    max_size=app_settings.CACHE_MAX_SIZE,
    ttl_seconds=app_settings.CACHE_TTL_SECONDS,
)


class KeyManager:
    """
    Resolve, validate, provision, and cache schema-local Data Encryption Keys.

    Uses the process-local ``KeyCache`` for unwrapped DEK material and
    PostgreSQL advisory locks for provisioning new primary keys.
    """

    def __init__(self, cache: KeyCache | None = None) -> None:
        """
        Initialize a ``KeyManager`` backed by the shared process-local cache by default.

        Args:
            cache (KeyCache, optional): Custom cache instance. Defaults to
                ``default_key_cache``.
        """
        self._cache = cache if cache is not None else default_key_cache

    def get_primary_key(self, using: str | None = None) -> "AbstractSecurityKey":
        """
        Return the active primary ``SecurityKey`` for the current schema.

        Args:
            using (str, optional): Django database alias override.

        Returns:
            AbstractSecurityKey: The current ``ACTIVE`` primary key row.

        Raises:
            KeyNotFoundError: No ``ACTIVE`` primary key exists in this schema.
        """
        qs = self._queryset(using)
        key = qs.filter(status=KeyStatus.ACTIVE, is_primary=True).first()

        if key is None:
            raise KeyNotFoundError(
                "No ACTIVE primary SecurityKey exists in the current schema."
            )

        return key

    def get_key_by_id(
        self,
        key_id: "UUID | str",
        using: str | None = None,
    ) -> "AbstractSecurityKey":
        """
        Fetch a ``SecurityKey`` by primary key inside the current schema.

        Args:
            key_id (UUID | str): Primary key of the target ``SecurityKey``.
            using (str, optional): Django database alias override.

        Returns:
            AbstractSecurityKey: The matching key row.

        Raises:
            KeyNotFoundError: No key with ``key_id`` exists in this schema.
        """
        qs = self._queryset(using)
        key = qs.filter(pk=key_id).first()

        if key is None:
            raise KeyNotFoundError(
                f"SecurityKey '{key_id}' not found in the current schema."
            )

        return key

    def get_raw_dek(
        self,
        key: "AbstractSecurityKey",
        using: str | None = None,
        *,
        for_encrypt: bool = False,
    ) -> bytes:
        """
        Return the unwrapped DEK bytes for ``key``, enforcing lifecycle guards.

        Args:
            key (AbstractSecurityKey): Key row whose DEK should be unwrapped.
            using (str, optional): Django database alias override.
            for_encrypt (bool, optional): When True, requires ``key.can_encrypt``
                (only ``ACTIVE`` primary keys). Defaults to False.

        Returns:
            bytes: Unwrapped raw 32-byte DEK material.

        Raises:
            KeyRevokedError: ``key`` is ``REVOKED``.
            KeyNotActiveError: ``for_encrypt=True`` and ``key`` cannot encrypt.
            KeyProviderError: Unwrapping via the configured provider failed.
        """
        self.validate_key_usage(key, for_encrypt=for_encrypt)
        cache_key = self._build_cache_key(key.pk, using=using)

        def _load_dek() -> bytes:
            provider = get_key_provider(key.provider)
            return provider.unwrap_key(key.encrypted_key, key.provider_key_id)

        return self._cache.get_or_load(
            cache_key,
            _load_dek,
            ttl_seconds=app_settings.CACHE_TTL_SECONDS,
        )

    def validate_key_usage(
        self,
        key: "AbstractSecurityKey",
        *,
        for_encrypt: bool,
    ) -> None:
        """
        Enforce fail-closed lifecycle checks before encryption or decryption.

        Args:
            key (AbstractSecurityKey): Target key row.
            for_encrypt (bool): Whether the caller intends to encrypt new data.

        Raises:
            KeyRevokedError: ``key.status == KeyStatus.REVOKED``.
            KeyNotActiveError: ``for_encrypt=True`` and ``key`` is not active primary.
        """
        if key.status == KeyStatus.REVOKED:
            raise KeyRevokedError(
                f"SecurityKey v{key.version} is REVOKED and cannot be used."
            )

        if for_encrypt and not key.can_encrypt:
            raise KeyNotActiveError(
                f"SecurityKey v{key.version} ({key.status}) cannot encrypt new data."
            )

    def provision_primary_key(
        self,
        algorithm: str | None = None,
        using: str | None = None,
    ) -> "AbstractSecurityKey":
        """
        Create the initial ``ACTIVE`` primary DEK under an exclusive advisory lock.

        Idempotent: if an active primary already exists in the schema, it is
        returned unchanged without inserting a second row.

        Side effects:
        - Acquires an exclusive advisory lock inside ``transaction.atomic``.
        - Inserts one ``SecurityKey`` row when none exists.

        Args:
            algorithm (str, optional): Encryption algorithm for the new DEK.
                Defaults to ``app_settings.DEFAULT_ALGORITHM``.
            using (str, optional): Django database alias override.

        Returns:
            AbstractSecurityKey: Existing or newly created primary key.
        """
        with exclusive_key_lock(using=using):
            db_alias, _ = get_schema_and_alias(using)
            existing = self._get_primary_or_none(db_alias)

            if existing is not None:
                return existing

            return self._create_primary_key(
                version=self._next_version(db_alias),
                algorithm=algorithm or app_settings.DEFAULT_ALGORITHM,
                db_alias=db_alias,
            )

    def create_replacement_primary(
        self,
        *,
        algorithm: str | None = None,
        db_alias: str,
    ) -> "AbstractSecurityKey":
        """
        Insert a new ``ACTIVE`` primary key using the next monotonic schema version.

        Caller must hold ``exclusive_key_lock`` and have already retired the
        previous primary key in the same transaction.

        Args:
            algorithm (str, optional): Encryption algorithm for the new DEK.
                Defaults to ``app_settings.DEFAULT_ALGORITHM``.
            db_alias (str): Database alias owning the active transaction.

        Returns:
            AbstractSecurityKey: Newly inserted ``ACTIVE`` primary key.
        """
        return self._create_primary_key(
            version=self._next_version(db_alias),
            algorithm=algorithm or app_settings.DEFAULT_ALGORITHM,
            db_alias=db_alias,
        )

    def schedule_key_invalidation(
        self,
        key_id: "UUID | str",
        using: str | None = None,
    ) -> None:
        """
        Invalidate the process-local cache entry for ``key_id`` after commit.

        Args:
            key_id (UUID | str): Key UUID to evict after the transaction commits.
            using (str, optional): Django database alias override.
        """
        cache_key = self._build_cache_key(key_id, using=using)
        db_alias = cache_key[0]

        transaction.on_commit(
            lambda: self._cache.invalidate(cache_key),
            using=db_alias,
        )

    def invalidate_key_cache(
        self,
        key_id: "UUID | str",
        using: str | None = None,
    ) -> None:
        """
        Immediately evict a single key entry from the process-local cache.
        """
        self._cache.invalidate(self._build_cache_key(key_id, using=using))

    def invalidate_schema_cache(self, using: str | None = None) -> None:
        """
        Immediately evict all cached entries for the current schema.
        """
        db_alias, schema_name = get_schema_and_alias(using)
        self._cache.invalidate_schema(db_alias, schema_name)

    def _queryset(self, using: str | None = None):
        """
        Return the ``SecurityKey`` manager queryset scoped to ``using`` if provided.
        """
        security_key_model = get_security_key_model()
        return (
            security_key_model.objects.using(using)
            if using is not None
            else security_key_model.objects
        )

    def _build_cache_key(
        self,
        key_id: "UUID | str",
        using: str | None = None,
    ) -> CacheKey:
        """
        Build a tenant-scoped cache key tuple ``(db_alias, schema, key_id)``.
        """
        db_alias, schema_name = get_schema_and_alias(using)
        return (db_alias, schema_name, str(key_id))

    def _get_primary_or_none(self, db_alias: str) -> "AbstractSecurityKey | None":
        """
        Return the current ``ACTIVE`` primary key or ``None`` if unprovisioned.
        """
        return (
            self._queryset(db_alias)
            .filter(status=KeyStatus.ACTIVE, is_primary=True)
            .first()
        )

    def _next_version(self, db_alias: str) -> int:
        """
        Return the next monotonic ``SecurityKey`` version number for this schema.
        """
        latest = (
            self._queryset(db_alias)
            .order_by("-version")
            .values_list("version", flat=True)
            .first()
        )
        return (latest or 0) + 1

    def _create_primary_key(
        self,
        *,
        version: int,
        algorithm: str,
        db_alias: str,
    ) -> "AbstractSecurityKey":
        """
        Wrap a freshly generated DEK and persist it as the ``ACTIVE`` primary key.
        """
        provider_type = app_settings.KEY_PROVIDER
        provider_key_id = app_settings.ACTIVE_KEK_ID
        provider = get_key_provider(provider_type)

        # Validate algorithm before generating or persisting key material.
        EncryptionService.encrypt(
            "",
            raw_dek=b"\x00" * DEK_BYTES,
            key_id="check",
            algorithm=algorithm,
        )

        raw_dek = os.urandom(DEK_BYTES)
        wrapped = provider.wrap_key(raw_dek, provider_key_id)

        security_key_model = get_security_key_model()
        return security_key_model.objects.using(db_alias).create(
            encrypted_key=wrapped,
            provider=provider_type,
            provider_key_id=provider_key_id,
            version=version,
            algorithm=algorithm,
            is_primary=True,
            status=KeyStatus.ACTIVE,
        )
