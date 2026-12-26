"""
End-to-end lifecycle tests for security keys, encryption, rotation, and revocation.

Covers provisioning, multi-algorithm rotation, KEK retention/fail-closed behavior,
lazy save migration, multi-batch eager Celery revocation, admin actions/permissions,
Integration/BaseService fresh credential reads, and multi-tenant isolation.
"""

import json

import pytest
from django.contrib.auth.models import Permission
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory
from django_tenants.utils import schema_context

from core.apps.integrations import get_credentials_manager_model
from core.apps.integrations.admin import CredentialsManagerAdmin
from core.apps.integrations.factories import (
    CredentialsManagerFactory,
    IntegrationFactory,
)
from core.apps.security import get_security_key_model
from core.apps.security.admin import SecurityKeyAdmin
from core.apps.security.admin_mixins import DECRYPT_PERMISSION
from core.apps.security.constants import (
    EncryptionAlgorithm,
    KeyProviderType,
    KeyStatus,
)
from core.apps.security.exceptions import (
    KeyNotActiveError,
    KeyProviderError,
    KeyRevocationBlockedError,
    KeyRevokedError,
)
from core.apps.security.factories import make_test_kek
from core.apps.security.services.encryption import EncryptionService
from core.apps.security.services.key_manager import KeyManager
from core.apps.security.services.rotation import KeyRotationService
from core.apps.users.factories import UserFactory
from core.libraries.admin_settings.sites import private_admin_site
from core.services.base import BaseService

SecurityKey = get_security_key_model()
CredentialsManager = get_credentials_manager_model()


def _make_admin_request(user, *, method: str = "post", payload: dict | None = None):
    """Build an authenticated admin request with session and message storage."""
    factory = RequestFactory()
    if method == "post" and payload is not None:
        request = factory.post(
            "/",
            data=json.dumps(payload),
            content_type="application/json",
        )
    else:
        request = factory.post("/")
    request.user = user
    request.session = {}
    request._messages = FallbackStorage(request)
    return request


@pytest.mark.e2e
@pytest.mark.django_db
class TestSecurityKeyAddAndRotateE2E:
    """E2E scenarios for adding keys, multi-algorithm rotation, and KEK retention."""

    def test_provision_idempotent_and_multi_algorithm_rotation(self) -> None:
        """Provisioning is idempotent; rotating across fernet/GCM/CBC preserves reads."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)

        key_v1 = key_manager.provision_primary_key(algorithm=EncryptionAlgorithm.FERNET)
        assert key_manager.provision_primary_key().pk == key_v1.pk

        creds_v1 = CredentialsManagerFactory(
            security_key=key_v1,
            details={"api_key": "fernet-secret"},  # pragma: allowlist secret
        )

        key_v2, retired_v1 = rotation.rotate_primary_key(
            algorithm=EncryptionAlgorithm.AES_256_GCM
        )
        assert retired_v1.status == KeyStatus.RETIRED
        assert retired_v1.is_primary is False
        assert key_v2.status == KeyStatus.ACTIVE
        assert key_v2.is_primary is True
        assert key_v2.algorithm == EncryptionAlgorithm.AES_256_GCM

        creds_v2 = CredentialsManagerFactory(
            security_key=key_v2,
            details={"api_key": "gcm-secret"},  # pragma: allowlist secret
        )

        key_v3, retired_v2 = rotation.rotate_primary_key(
            algorithm=EncryptionAlgorithm.AES_256_CBC
        )
        assert retired_v2.status == KeyStatus.RETIRED
        assert key_v3.algorithm == EncryptionAlgorithm.AES_256_CBC

        creds_v3 = CredentialsManagerFactory(
            security_key=key_v3,
            details={"api_key": "cbc-secret"},  # pragma: allowlist secret
        )

        # All historical rows still decrypt cleanly with their owning key algorithm.
        assert CredentialsManager.objects.get(pk=creds_v1.pk).get_credentials() == {
            "api_key": "fernet-secret"  # pragma: allowlist secret
        }
        assert CredentialsManager.objects.get(pk=creds_v2.pk).get_credentials() == {
            "api_key": "gcm-secret"  # pragma: allowlist secret
        }
        assert CredentialsManager.objects.get(pk=creds_v3.pk).get_credentials() == {
            "api_key": "cbc-secret"  # pragma: allowlist secret
        }

        # Retired keys reject new encryption.
        with pytest.raises(KeyNotActiveError):
            key_manager.get_raw_dek(retired_v1, for_encrypt=True)

    def test_admin_add_key_wraps_dek_and_kek_retention_fails_closed(
        self, settings
    ) -> None:
        """Missing historical KEK fails closed; restoring it recovers decryption."""
        kek_1 = make_test_kek()
        kek_2 = make_test_kek()
        settings.CORE_SECURITY_SETTINGS = {
            **getattr(settings, "CORE_SECURITY_SETTINGS", {}),
            "ACTIVE_KEK_ID": "e2e-kek-1",
            "ENV_KEKS": {"e2e-kek-1": kek_1},
        }

        model_admin = SecurityKeyAdmin(SecurityKey, private_admin_site)
        superuser = UserFactory(is_staff=True, is_superuser=True)
        key_v1 = SecurityKey(
            provider=KeyProviderType.ENV,
            provider_key_id="e2e-kek-1",
            version=1,
            algorithm=EncryptionAlgorithm.FERNET,
            status=KeyStatus.ACTIVE,
            is_primary=True,
        )
        model_admin.save_model(
            _make_admin_request(superuser), key_v1, form=None, change=False
        )
        assert key_v1.encrypted_key.startswith("env:v1:e2e-kek-1:")

        creds = CredentialsManagerFactory(
            security_key=key_v1,
            details={"token": "kek-bound"},  # pragma: allowlist secret
        )

        # Rotate to a new KEK while accidentally dropping e2e-kek-1.
        key_manager = KeyManager()
        key_manager.invalidate_key_cache(key_v1.pk)
        settings.CORE_SECURITY_SETTINGS = {
            **settings.CORE_SECURITY_SETTINGS,
            "ACTIVE_KEK_ID": "e2e-kek-2",
            "ENV_KEKS": {"e2e-kek-2": kek_2},
        }
        with pytest.raises(KeyProviderError, match="Missing KEK"):
            CredentialsManager.objects.get(pk=creds.pk).get_credentials()

        # Restoring e2e-kek-1 alongside e2e-kek-2 recovers decryption immediately.
        settings.CORE_SECURITY_SETTINGS = {
            **settings.CORE_SECURITY_SETTINGS,
            "ACTIVE_KEK_ID": "e2e-kek-2",
            "ENV_KEKS": {"e2e-kek-1": kek_1, "e2e-kek-2": kek_2},
        }
        assert CredentialsManager.objects.get(pk=creds.pk).get_credentials() == {
            "token": "kek-bound"  # pragma: allowlist secret
        }


@pytest.mark.e2e
@pytest.mark.django_db
class TestSecurityKeyRetireAndRevokeE2E:
    """E2E scenarios for retiring, lazy migrating, and multi-batch eager revocation."""

    def test_retire_triggers_lazy_migration_on_partial_save(
        self, run_on_commit
    ) -> None:
        """Retiring v1 keeps reads working; partial save migrates all fields to v2."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)
        key_v1 = key_manager.provision_primary_key()
        creds = CredentialsManagerFactory(
            security_key=key_v1,
            details={"secret": "migrate-me"},  # pragma: allowlist secret
        )

        with run_on_commit():
            key_v2, retired_v1 = rotation.rotate_primary_key()

        assert retired_v1.status == KeyStatus.RETIRED

        # Reading does not implicitly rewrite the DB row.
        loaded = CredentialsManager.objects.get(pk=creds.pk)
        assert loaded.get_credentials() == {
            "secret": "migrate-me"  # pragma: allowlist secret
        }
        assert (
            CredentialsManager.objects.values_list("security_key_id", flat=True).get(
                pk=creds.pk
            )
            == key_v1.pk
        )

        # Partial save on a non-encrypted field lazily rotates security_key & ciphertext.
        loaded.name = "updated-provider"
        loaded.save(update_fields=["name"])

        reloaded = CredentialsManager.objects.get(pk=creds.pk)
        assert reloaded.security_key_id == key_v2.pk
        assert reloaded.name == "updated-provider"
        assert reloaded.get_credentials() == {
            "secret": "migrate-me"  # pragma: allowlist secret
        }

    def test_revoke_active_primary_migrates_multiple_batches_and_blocks_decrypt(
        self, run_on_commit
    ) -> None:
        """Revoking active primary rotates v2, drains 5 rows in batches of 2, revokes v1."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)
        key_v1 = key_manager.provision_primary_key()

        creds_list = [
            CredentialsManagerFactory(
                security_key=key_v1,
                details={
                    "index": idx,
                    "secret": f"val-{idx}",
                },  # pragma: allowlist secret
            )
            for idx in range(5)
        ]

        # Cannot revoke active primary without replacement.
        with pytest.raises(KeyRevocationBlockedError):
            rotation.begin_revocation(key_v1.pk, replace_primary=False)

        with run_on_commit():
            revoking = rotation.begin_revocation(key_v1.pk, replace_primary=True)

        assert revoking.status == KeyStatus.REVOKING
        # Finalization blocked while live rows remain.
        with pytest.raises(KeyRevocationBlockedError):
            rotation.finalize_revocation(revoking.pk)

        with run_on_commit():
            queued = rotation.queue_revocation_tasks(revoking.pk, batch_size=2)

        assert CredentialsManager._meta.label in queued

        revoking.refresh_from_db()
        assert revoking.status == KeyStatus.REVOKED
        assert revoking.revoked_at is not None

        new_primary = key_manager.get_primary_key()
        assert new_primary.pk != revoking.pk
        for idx, creds in enumerate(creds_list):
            reloaded = CredentialsManager.objects.get(pk=creds.pk)
            assert reloaded.security_key_id == new_primary.pk
            assert reloaded.get_credentials() == {
                "index": idx,
                "secret": f"val-{idx}",  # pragma: allowlist secret
            }

        with pytest.raises(KeyRevokedError):
            key_manager.get_raw_dek(revoking, for_encrypt=False)

    def test_revoke_retired_key_with_zero_references_finalizes_directly(
        self, run_on_commit
    ) -> None:
        """Revoking an unused RETIRED key completes without needing batch migration."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)
        key_manager.provision_primary_key()

        with run_on_commit():
            _, retired_v1 = rotation.rotate_primary_key()

        with run_on_commit():
            revoking = rotation.begin_revocation(retired_v1.pk)
            rotation.queue_revocation_tasks(revoking.pk)

        revoking.refresh_from_db()
        assert revoking.status == KeyStatus.REVOKED

    def test_admin_retire_and_revoke_actions_skip_invalid_and_enforce_superuser(
        self, run_on_commit
    ) -> None:
        """Admin actions require superuser, skip non-primary retire, and revoke cleanly."""
        model_admin = SecurityKeyAdmin(SecurityKey, private_admin_site)
        key_v1 = KeyManager().provision_primary_key()

        staff_req = _make_admin_request(UserFactory(is_staff=True, is_superuser=False))
        model_admin.retire_selected_keys(
            staff_req, SecurityKey.objects.filter(pk=key_v1.pk)
        )
        key_v1.refresh_from_db()
        assert key_v1.status == KeyStatus.ACTIVE

        super_req = _make_admin_request(UserFactory(is_staff=True, is_superuser=True))
        with run_on_commit():
            model_admin.retire_selected_keys(
                super_req, SecurityKey.objects.filter(pk=key_v1.pk)
            )
        key_v1.refresh_from_db()
        assert key_v1.status == KeyStatus.RETIRED

        # Retiring an already-retired key is skipped cleanly.
        model_admin.retire_selected_keys(
            super_req, SecurityKey.objects.filter(pk=key_v1.pk)
        )
        key_v1.refresh_from_db()
        assert key_v1.status == KeyStatus.RETIRED

        with run_on_commit():
            model_admin.revoke_selected_keys(
                super_req, SecurityKey.objects.filter(pk=key_v1.pk)
            )
        key_v1.refresh_from_db()
        assert key_v1.status == KeyStatus.REVOKED


@pytest.mark.e2e
@pytest.mark.django_db
class TestSecurityServiceAndIsolationE2E:
    """E2E tests for service credential hooks, admin decrypt perm, and tenancy."""

    def test_service_get_credentials_and_admin_decrypt_permission_flow(self) -> None:
        """Service reads stay fresh across updates; admin toggle enforces permission."""
        creds = CredentialsManagerFactory(
            details={"api_key": "initial-e2e"}  # pragma: allowlist secret
        )
        integration = IntegrationFactory(credentials=creds)
        service = BaseService()
        service._integration = integration

        assert service.get_credentials() == {
            "api_key": "initial-e2e"  # pragma: allowlist secret
        }
        assert not hasattr(service, "credentials")

        # Update via a separate model instance; service must read fresh value.
        CredentialsManager.objects.get(pk=creds.pk).set_credentials(
            {"api_key": "rotated-e2e"}  # pragma: allowlist secret
        )
        assert service.get_credentials() == {
            "api_key": "rotated-e2e"  # pragma: allowlist secret
        }

        creds_admin = CredentialsManagerAdmin(CredentialsManager, private_admin_site)
        no_perm_user = UserFactory(is_staff=True)
        denied = creds_admin.toggle_field_encryption(
            _make_admin_request(
                no_perm_user, payload={"action": "decrypt", "field": "details"}
            ),
            str(creds.pk),
        )
        assert denied.status_code == 403

        perm_user = UserFactory(is_staff=True)
        app_label, codename = DECRYPT_PERMISSION.split(".")
        perm_user.user_permissions.add(
            Permission.objects.get(content_type__app_label=app_label, codename=codename)
        )
        dec_resp = creds_admin.toggle_field_encryption(
            _make_admin_request(
                perm_user, payload={"action": "decrypt", "field": "details"}
            ),
            str(creds.pk),
        )
        assert dec_resp.status_code == 200
        assert json.loads(dec_resp.content)["value"] == {
            "api_key": "rotated-e2e"  # pragma: allowlist secret
        }

        enc_resp = creds_admin.toggle_field_encryption(
            _make_admin_request(
                perm_user,
                payload={
                    "action": "encrypt",
                    "field": "details",
                    "value": {"api_key": "new-admin"},  # pragma: allowlist secret
                },
            ),
            str(creds.pk),
        )
        assert enc_resp.status_code == 200
        enc_body = json.loads(enc_resp.content)
        assert EncryptionService.is_encrypted(enc_body["value"]["api_key"]) is True

    def test_tenant_key_rotation_and_revocation_are_isolated(
        self, second_tenant, run_on_commit
    ) -> None:
        """Rotating and revoking keys in tenant A never affects tenant B."""
        key_manager = KeyManager()
        rotation = KeyRotationService(key_manager=key_manager)

        key_a = key_manager.provision_primary_key()
        creds_a = CredentialsManagerFactory(
            security_key=key_a,
            details={"secret": "tenant-a"},  # pragma: allowlist secret
        )

        with schema_context(second_tenant.schema_name):
            key_b = key_manager.provision_primary_key()
            creds_b = CredentialsManagerFactory(
                security_key=key_b,
                details={"secret": "tenant-b"},  # pragma: allowlist secret
            )

        with run_on_commit():
            revoking_a = rotation.begin_revocation(key_a.pk, replace_primary=True)
            rotation.queue_revocation_tasks(revoking_a.pk, batch_size=10)

        revoking_a.refresh_from_db()
        assert revoking_a.status == KeyStatus.REVOKED
        assert CredentialsManager.objects.get(pk=creds_a.pk).security_key_id != key_a.pk

        with schema_context(second_tenant.schema_name):
            key_b.refresh_from_db()
            assert key_b.status == KeyStatus.ACTIVE
            assert key_b.is_primary is True
            assert CredentialsManager.objects.get(pk=creds_b.pk).get_credentials() == {
                "secret": "tenant-b"  # pragma: allowlist secret
            }
