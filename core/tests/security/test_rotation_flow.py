"""End-to-end DB flow tests for key provisioning, rotation, and revocation."""

import pytest

from core.apps.integrations import get_credentials_manager_model
from core.apps.integrations.factories import CredentialsManagerFactory
from core.apps.security.cache import KeyCache
from core.apps.security.constants import KeyStatus
from core.apps.security.exceptions import (
    KeyRevocationBlockedError,
    KeyRevokedError,
)
from core.apps.security.services.key_manager import KeyManager
from core.apps.security.services.rotation import KeyRotationService
from core.apps.security.tasks import (
    finalize_key_revocation_task,
    migrate_key_batch_task,
)

CredentialsManager = get_credentials_manager_model()


@pytest.mark.django_db
class TestSecurityRotationFlows:
    """Verify provisioning, lazy rotation, discovery, and eager planned revocation."""

    def test_provision_and_rotate_primary_key(self, run_on_commit) -> None:
        """Provisioning is idempotent; rotation retires v1 and creates active v2."""
        cache = KeyCache(max_size=16, ttl_seconds=300)
        key_manager = KeyManager(cache=cache)
        rotation = KeyRotationService(key_manager=key_manager)

        first = key_manager.provision_primary_key()
        second = key_manager.provision_primary_key()
        assert second.pk == first.pk

        key_manager.get_raw_dek(first, for_encrypt=True)
        with run_on_commit():
            new_primary, old_retired = rotation.rotate_primary_key()

        old_retired.refresh_from_db()
        assert old_retired.status == KeyStatus.RETIRED
        assert old_retired.is_primary is False
        assert old_retired.retired_at is not None
        assert new_primary.status == KeyStatus.ACTIVE
        assert new_primary.is_primary is True
        assert new_primary.version == old_retired.version + 1

    def test_lazy_rotation_on_save_migrates_atomically(self) -> None:
        """Reading under v1 does not write; saving migrates row to v2 even with update_fields."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)
        key_v1 = key_manager.provision_primary_key()
        creds = CredentialsManagerFactory(
            security_key=key_v1,
            details={"api_key": "migrate-me"},  # pragma: allowlist secret
        )

        key_v2, _ = rotation.rotate_primary_key()
        loaded = CredentialsManager.objects.get(pk=creds.pk)

        assert loaded.details == {"api_key": "migrate-me"}  # pragma: allowlist secret
        assert (
            CredentialsManager.objects.values_list("security_key_id", flat=True).get(
                pk=creds.pk
            )
            == key_v1.pk
        )

        loaded.name = "sendgrid"
        loaded.save(update_fields=["name"])
        reloaded = CredentialsManager.objects.get(pk=creds.pk)

        assert reloaded.security_key_id == key_v2.pk
        assert reloaded.details == {
            "api_key": "migrate-me"  # pragma: allowlist secret
        }

    def test_eager_planned_revocation_discovers_and_migrates_all_rows(
        self, run_on_commit
    ) -> None:
        """begin_revocation -> batch migration -> finalize marks key REVOKED safely."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)
        key_v1 = key_manager.provision_primary_key()
        creds = CredentialsManagerFactory(
            security_key=key_v1,
            details={"token": "eager-secret"},
        )

        discovered = rotation.discover_encrypted_models()
        assert CredentialsManager in discovered

        with pytest.raises(KeyRevocationBlockedError):
            rotation.begin_revocation(key_v1.pk, replace_primary=False)

        with run_on_commit():
            revoking = rotation.begin_revocation(key_v1.pk, replace_primary=True)

        assert revoking.status == KeyStatus.REVOKING
        assert rotation.count_live_references(revoking) == {
            CredentialsManager._meta.label: 1
        }

        with pytest.raises(KeyRevocationBlockedError):
            rotation.finalize_revocation(revoking.pk)

        with run_on_commit():
            migrated = migrate_key_batch_task.run(
                schema_name="test_schema",
                key_id=str(revoking.pk),
                model_label=CredentialsManager._meta.label,
                batch_size=10,
            )
            status = finalize_key_revocation_task.run(
                schema_name="test_schema",
                key_id=str(revoking.pk),
            )

        assert migrated == 1
        assert status == KeyStatus.REVOKED
        revoking.refresh_from_db()
        assert revoking.revoked_at is not None

        reloaded = CredentialsManager.objects.get(pk=creds.pk)
        assert reloaded.security_key_id != revoking.pk
        assert reloaded.details == {"token": "eager-secret"}

        with pytest.raises(KeyRevokedError):
            key_manager.get_raw_dek(revoking, for_encrypt=False)
