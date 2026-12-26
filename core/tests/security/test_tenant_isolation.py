"""Tenant isolation tests for advisory locks, KeyCache, and SecurityKey resolution."""

import pytest
from django_tenants.utils import schema_context

from core.apps.integrations.factories import CredentialsManagerFactory
from core.apps.security.cache import KeyCache
from core.apps.security.exceptions import KeyNotFoundError
from core.apps.security.locking import compute_advisory_lock_id
from core.apps.security.services.key_manager import KeyManager
from core.exceptions import RegistryException
from core.utils.cache import LocalCacheHandler, ThreadSafeTTLCache
from core.utils.database.locking import LazyAdvisoryLockRegistry, to_lock_int32


class TestAdvisoryLockAndCacheIsolation:
    """Verify deterministic SHA-256 lock IDs and schema-scoped cache isolation."""

    def test_advisory_lock_id_is_deterministic_signed_int32_pair(self) -> None:
        """
        Lock IDs are stable across calls and fit PostgreSQL two-arg int32 bounds.
        """
        first = compute_advisory_lock_id("default", "tenant_a")
        second = compute_advisory_lock_id("default", "tenant_a")

        assert first == second
        assert isinstance(first, tuple)
        assert len(first) == 2
        for part in first:
            assert -(2**31) <= part < 2**31

    def test_advisory_lock_registry_enforces_uniqueness(self) -> None:
        """
        LazyAdvisoryLockRegistry allows idempotent repeat registration but blocks conflicts.
        """
        registry = LazyAdvisoryLockRegistry()
        registry.contribute(("billing", "invoice"), owner="core.apps.billing")
        registry.contribute(("billing", "invoice"), owner="core.apps.billing")

        assert registry.is_registered("billing", "invoice")

        with pytest.raises(RegistryException, match="already registered"):
            registry.contribute(("billing", "invoice"), owner="core.apps.other")

        with pytest.raises(ValueError, match="signed 32-bit"):
            to_lock_int32(2**31)

    def test_local_cache_handler_returns_local_ttl_cache(self) -> None:
        """
        Named process-local cache handler returns isolated LocalTTLCache instances.
        """
        handler = LocalCacheHandler(
            {
                "test_security_a": {"MAX_SIZE": 16, "TTL_SECONDS": 60},
                "test_security_b": {"MAX_SIZE": 32, "TTL_SECONDS": 120},
            }
        )
        cache_a = handler["test_security_a"]
        cache_b = handler["test_security_b"]

        assert isinstance(cache_a, ThreadSafeTTLCache)
        assert cache_a.max_size == 16
        assert cache_b.max_size == 32
        assert cache_a is not cache_b

    def test_advisory_lock_id_differs_across_schemas_and_aliases(self) -> None:
        """Distinct (db_alias, schema) pairs yield independent advisory lock IDs."""
        lock_a = compute_advisory_lock_id("default", "tenant_a")
        lock_b = compute_advisory_lock_id("default", "tenant_b")
        lock_replica = compute_advisory_lock_id("replica", "tenant_a")

        assert len({lock_a, lock_b, lock_replica}) == 3

    def test_cache_entries_isolated_by_db_alias_schema_and_key_id(self) -> None:
        """Identical key IDs across schemas never leak or collide in KeyCache."""
        cache = KeyCache(max_size=16, ttl_seconds=60)
        key_a = ("default", "tenant_a", "uuid-1")
        key_b = ("default", "tenant_b", "uuid-1")
        key_c = ("analytics", "tenant_a", "uuid-1")

        cache.set(key_a, b"dek-a")
        cache.set(key_b, b"dek-b")
        cache.set(key_c, b"dek-c")

        assert cache.get(key_a) == b"dek-a"
        assert cache.get(key_b) == b"dek-b"
        assert cache.get(key_c) == b"dek-c"


@pytest.mark.django_db
class TestSchemaScopedKeyIsolation:
    """Verify tenant schemas hold independent SecurityKeys and block cross-reads."""

    def test_tenants_cannot_resolve_or_decrypt_each_others_keys(
        self, second_tenant
    ) -> None:
        """A key provisioned in tenant A is invisible inside tenant B."""
        key_manager = KeyManager()
        key_a = key_manager.provision_primary_key()
        creds_a = CredentialsManagerFactory(
            security_key=key_a,
            details={"secret": "tenant-a-only"},  # pragma: allowlist secret
        )

        with schema_context(second_tenant.schema_name):
            key_b = key_manager.provision_primary_key()

            assert key_b.pk != key_a.pk
            with pytest.raises(KeyNotFoundError):
                key_manager.get_key_by_id(key_a.pk)

        assert creds_a.details == {
            "secret": "tenant-a-only"  # pragma: allowlist secret
        }
