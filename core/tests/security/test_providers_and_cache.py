"""Unit tests for EnvironmentKeyProvider and process-local KeyCache."""

import base64
import os
import threading

import pytest

from core.apps.security.cache import KeyCache
from core.apps.security.constants import KeyProviderType
from core.apps.security.exceptions import KeyProviderError
from core.apps.security.factories import make_test_kek
from core.apps.security.providers import EnvironmentKeyProvider
from core.apps.security.registry import (
    encryption_algorithm_registry,
    key_provider_registry,
)
from core.apps.security.utils import get_key_provider


def _set_keks(settings, keks: dict[str, str], active_id: str) -> None:
    """Configure CORE_SECURITY_SETTINGS ENV_KEKS and ACTIVE_KEK_ID for a test."""
    settings.CORE_SECURITY_SETTINGS = {
        **getattr(settings, "CORE_SECURITY_SETTINGS", {}),
        "ENV_KEKS": keks,
        "ACTIVE_KEK_ID": active_id,
    }


class TestEnvironmentKeyProvider:
    """Verify EnvironmentKeyProvider wrap/unwrap, validation, and KEK retention."""

    def test_wrap_unwrap_round_trip(self, settings) -> None:
        """Wrapping and unwrapping a 32-byte DEK returns the original bytes."""
        _set_keks(settings, {"kek-v1": make_test_kek()}, "kek-v1")
        provider = EnvironmentKeyProvider()
        raw_dek = os.urandom(32)

        wrapped = provider.wrap_key(raw_dek, "kek-v1")
        unwrapped = provider.unwrap_key(wrapped, "kek-v1")

        assert wrapped.startswith("env:v1:kek-v1:")
        assert unwrapped == raw_dek

    def test_missing_kek_fails_closed(self, settings) -> None:
        """Missing provider_key_id in ENV_KEKS raises KeyProviderError."""
        _set_keks(settings, {}, "kek-missing")
        provider = EnvironmentKeyProvider()

        with pytest.raises(KeyProviderError, match="Missing KEK"):
            provider.wrap_key(os.urandom(32), "kek-missing")

    def test_malformed_and_wrong_length_kek_fail_closed(self, settings) -> None:
        """Invalid base64 and non-256-bit KEKs are rejected."""
        short_kek = base64.b64encode(os.urandom(16)).decode("ascii")
        _set_keks(
            settings,
            {"bad-b64": "not!valid!base64", "short": short_kek},
            "bad-b64",
        )
        provider = EnvironmentKeyProvider()

        with pytest.raises(KeyProviderError, match="Malformed base64"):
            provider.wrap_key(os.urandom(32), "bad-b64")

        with pytest.raises(KeyProviderError, match="32 bytes"):
            provider.wrap_key(os.urandom(32), "short")

    def test_invalid_dek_length_fails_closed(self, settings) -> None:
        """EnvironmentKeyProvider refuses to wrap DEKs that are not 32 bytes."""
        _set_keks(settings, {"kek-v1": make_test_kek()}, "kek-v1")
        provider = EnvironmentKeyProvider()

        with pytest.raises(KeyProviderError, match="32 bytes"):
            provider.wrap_key(b"too-short", "kek-v1")

    def test_unwrap_mismatched_key_id_or_tampered_payload_fails_closed(
        self, settings
    ) -> None:
        """Unwrapping with a different key id or tampered bytes raises KeyProviderError."""
        _set_keks(
            settings,
            {"kek-v1": make_test_kek(), "kek-v2": make_test_kek()},
            "kek-v1",
        )
        provider = EnvironmentKeyProvider()
        wrapped = provider.wrap_key(os.urandom(32), "kek-v1")

        with pytest.raises(KeyProviderError, match="does not match"):
            provider.unwrap_key(wrapped, "kek-v2")

        prefix, token = wrapped.rsplit(":", 1)
        raw = bytearray(base64.urlsafe_b64decode(token.encode("ascii")))
        raw[-1] ^= 0x01
        tampered = f"{prefix}:{base64.urlsafe_b64encode(bytes(raw)).decode('ascii')}"

        with pytest.raises(KeyProviderError, match="invalid KEK or tag"):
            provider.unwrap_key(tampered, "kek-v1")

    def test_historical_kek_retention_allows_unwrap_after_rotation(
        self, settings
    ) -> None:
        """DEKs wrapped under kek-v1 stay readable when kek-v1 remains in ENV_KEKS."""
        kek_v1 = make_test_kek()
        kek_v2 = make_test_kek()
        _set_keks(settings, {"kek-v1": kek_v1}, "kek-v1")
        provider = EnvironmentKeyProvider()
        dek_v1 = os.urandom(32)
        wrapped_v1 = provider.wrap_key(dek_v1, "kek-v1")

        _set_keks(settings, {"kek-v1": kek_v1, "kek-v2": kek_v2}, "kek-v2")
        dek_v2 = os.urandom(32)
        wrapped_v2 = provider.wrap_key(dek_v2, "kek-v2")

        assert provider.unwrap_key(wrapped_v1, "kek-v1") == dek_v1
        assert provider.unwrap_key(wrapped_v2, "kek-v2") == dek_v2

    def test_get_key_provider_rejects_unknown_type(self) -> None:
        """
        Resolve ENV from ClassRegistry and fail closed for unregistered providers.
        """
        assert isinstance(get_key_provider(KeyProviderType.ENV), EnvironmentKeyProvider)
        assert key_provider_registry.get(KeyProviderType.ENV) is EnvironmentKeyProvider
        assert KeyProviderType.AWS_KMS.value == "AWS_KMS"
        assert encryption_algorithm_registry.get("fernet") is not None

        with pytest.raises(KeyProviderError, match="Unsupported key provider"):
            get_key_provider(KeyProviderType.AWS_KMS)

        with pytest.raises(KeyProviderError, match="Unsupported key provider"):
            get_key_provider("UNKNOWN_KMS")


class TestKeyCache:
    """Verify TTL expiry, LRU eviction, invalidation, isolation, and single-flight."""

    def test_ttl_expiry_evicts_stale_entry(self, monkeypatch) -> None:
        """Expired cache entries are discarded and return None on lookup."""
        now = 100.0
        monkeypatch.setattr(
            "core.utils.cache.thread_safe_ttl.time.monotonic",
            lambda: now,
        )
        cache = KeyCache(max_size=4, ttl_seconds=10)
        key = ("default", "tenant_a", "k1")

        cache.set(key, b"dek-1")
        assert cache.get(key) == b"dek-1"

        now = 111.0
        assert cache.get(key) is None

    def test_bounded_max_size_evicts_least_recently_used(self) -> None:
        """Exceeding max_size evicts the least recently accessed entry."""
        cache = KeyCache(max_size=2, ttl_seconds=60)
        k1 = ("default", "t", "1")
        k2 = ("default", "t", "2")
        k3 = ("default", "t", "3")

        cache.set(k1, b"v1")
        cache.set(k2, b"v2")
        assert cache.get(k1) == b"v1"
        cache.set(k3, b"v3")

        assert cache.get(k2) is None
        assert cache.get(k1) == b"v1"
        assert cache.get(k3) == b"v3"

    def test_invalidate_and_invalidate_schema(self) -> None:
        """Invalidation removes only the requested entry or (db_alias, schema) slice."""
        cache = KeyCache(max_size=8, ttl_seconds=60)
        a1 = ("default", "tenant_a", "k1")
        a2 = ("default", "tenant_a", "k2")
        b1 = ("default", "tenant_b", "k1")

        cache.set(a1, b"a1")
        cache.set(a2, b"a2")
        cache.set(b1, b"b1")

        cache.invalidate(a1)
        assert cache.get(a1) is None
        assert cache.get(a2) == b"a2"

        cache.invalidate_schema("default", "tenant_a")
        assert cache.get(a2) is None
        assert cache.get(b1) == b"b1"

    def test_isolation_by_db_alias_schema_and_key_id(self) -> None:
        """Same key_id under different db_alias or schema never shares cached bytes."""
        cache = KeyCache(max_size=8, ttl_seconds=60)
        k_pub = ("default", "public", "same-id")
        k_a = ("default", "tenant_a", "same-id")
        k_other_db = ("replica", "tenant_a", "same-id")

        cache.set(k_pub, b"pub")
        cache.set(k_a, b"a")
        cache.set(k_other_db, b"rep")

        assert cache.get(k_pub) == b"pub"
        assert cache.get(k_a) == b"a"
        assert cache.get(k_other_db) == b"rep"

    def test_single_flight_loads_once_under_concurrency(self) -> None:
        """Concurrent cache misses for the same key invoke the loader exactly once."""
        cache = KeyCache(max_size=4, ttl_seconds=60)
        key = ("default", "tenant_a", "hot-key")
        barrier = threading.Barrier(4)
        load_count = 0
        count_lock = threading.Lock()
        results: list[bytes] = []

        def _loader() -> bytes:
            nonlocal load_count
            with count_lock:
                load_count += 1
            return b"loaded-dek"

        def _worker() -> None:
            barrier.wait()
            results.append(cache.get_or_load(key, _loader))

        threads = [threading.Thread(target=_worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert load_count == 1
        assert results == [b"loaded-dek"] * 4
