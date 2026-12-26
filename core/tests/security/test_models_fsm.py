"""FSM transition, gating, and constraint tests for SecurityKey."""

import pytest
from django.db import IntegrityError, transaction

from core.apps.security.constants import KeyStatus
from core.apps.security.exceptions import (
    InvalidKeyTransitionError,
    KeyNotActiveError,
    KeyRevokedError,
)
from core.apps.security.factories import SecurityKeyFactory
from core.apps.security.services.key_manager import KeyManager


class TestSecurityKeyFSM:
    """One test per row of the SecurityKey FSM transition table."""

    @pytest.mark.parametrize(
        ("source", "target"),
        [
            (KeyStatus.ACTIVE, KeyStatus.RETIRED),
            (KeyStatus.ACTIVE, KeyStatus.REVOKING),
            (KeyStatus.RETIRED, KeyStatus.REVOKING),
            (KeyStatus.REVOKING, KeyStatus.REVOKED),
        ],
    )
    def test_valid_transition_allowed(self, source: str, target: str) -> None:
        """Documented FSM transitions pass validate_transition without error."""
        key = SecurityKeyFactory.build(
            status=source,
            is_primary=(source == KeyStatus.ACTIVE),
        )

        key.validate_transition(target)

    @pytest.mark.parametrize(
        ("source", "target"),
        [
            (KeyStatus.ACTIVE, KeyStatus.ACTIVE),
            (KeyStatus.ACTIVE, KeyStatus.REVOKED),
            (KeyStatus.RETIRED, KeyStatus.ACTIVE),
            (KeyStatus.RETIRED, KeyStatus.RETIRED),
            (KeyStatus.RETIRED, KeyStatus.REVOKED),
            (KeyStatus.REVOKING, KeyStatus.ACTIVE),
            (KeyStatus.REVOKING, KeyStatus.RETIRED),
            (KeyStatus.REVOKING, KeyStatus.REVOKING),
            (KeyStatus.REVOKED, KeyStatus.ACTIVE),
            (KeyStatus.REVOKED, KeyStatus.RETIRED),
            (KeyStatus.REVOKED, KeyStatus.REVOKING),
            (KeyStatus.REVOKED, KeyStatus.REVOKED),
        ],
    )
    def test_invalid_transition_raises(self, source: str, target: str) -> None:
        """Undocumented or backwards FSM transitions raise InvalidKeyTransitionError."""
        key = SecurityKeyFactory.build(
            status=source,
            is_primary=(source == KeyStatus.ACTIVE),
        )

        with pytest.raises(InvalidKeyTransitionError):
            key.validate_transition(target)

    @pytest.mark.parametrize(
        ("status", "is_primary", "can_encrypt", "can_decrypt"),
        [
            (KeyStatus.ACTIVE, True, True, True),
            (KeyStatus.ACTIVE, False, False, True),
            (KeyStatus.RETIRED, False, False, True),
            (KeyStatus.REVOKING, False, False, True),
            (KeyStatus.REVOKED, False, False, False),
        ],
    )
    def test_encrypt_decrypt_gating_properties(
        self,
        status: str,
        is_primary: bool,
        can_encrypt: bool,
        can_decrypt: bool,
    ) -> None:
        """can_encrypt requires ACTIVE+primary; can_decrypt rejects only REVOKED."""
        key = SecurityKeyFactory.build(status=status, is_primary=is_primary)

        assert key.can_encrypt is can_encrypt
        assert key.can_decrypt is can_decrypt

    def test_validate_key_usage_enforces_lifecycle_guards(self) -> None:
        """KeyManager.validate_key_usage fails closed for non-active and revoked keys."""
        manager = KeyManager()
        active_primary = SecurityKeyFactory.build(
            status=KeyStatus.ACTIVE, is_primary=True
        )
        active_non_primary = SecurityKeyFactory.build(
            status=KeyStatus.ACTIVE, is_primary=False
        )
        retired = SecurityKeyFactory.build(status=KeyStatus.RETIRED, is_primary=False)
        revoking = SecurityKeyFactory.build(status=KeyStatus.REVOKING, is_primary=False)
        revoked = SecurityKeyFactory.build(status=KeyStatus.REVOKED, is_primary=False)

        manager.validate_key_usage(active_primary, for_encrypt=True)
        manager.validate_key_usage(active_primary, for_encrypt=False)
        manager.validate_key_usage(retired, for_encrypt=False)
        manager.validate_key_usage(revoking, for_encrypt=False)

        with pytest.raises(KeyNotActiveError):
            manager.validate_key_usage(active_non_primary, for_encrypt=True)

        with pytest.raises(KeyNotActiveError):
            manager.validate_key_usage(retired, for_encrypt=True)

        with pytest.raises(KeyNotActiveError):
            manager.validate_key_usage(revoking, for_encrypt=True)

        with pytest.raises(KeyRevokedError):
            manager.validate_key_usage(revoked, for_encrypt=False)

        with pytest.raises(KeyRevokedError):
            manager.validate_key_usage(revoked, for_encrypt=True)

    def test_str_never_exposes_wrapped_key_material(self) -> None:
        """String representation includes version/status/algorithm but not encrypted_key."""
        key = SecurityKeyFactory.build(version=7, status=KeyStatus.ACTIVE)

        text = str(key)

        assert "v7" in text
        assert key.encrypted_key not in text


@pytest.mark.django_db
class TestSecurityKeyConstraints:
    """Verify database-level uniqueness and status/primary invariants."""

    def test_only_one_primary_key_allowed_per_schema(self) -> None:
        """Conditional unique constraint blocks a second is_primary=True key."""
        SecurityKeyFactory(version=1, status=KeyStatus.ACTIVE, is_primary=True)

        with pytest.raises(IntegrityError):
            SecurityKeyFactory(version=2, status=KeyStatus.ACTIVE, is_primary=True)

    def test_active_status_requires_is_primary_true(self) -> None:
        """Check constraint rejects ACTIVE with is_primary=False and RETIRED with True."""
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                SecurityKeyFactory(version=1, status=KeyStatus.ACTIVE, is_primary=False)

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                SecurityKeyFactory(version=2, status=KeyStatus.RETIRED, is_primary=True)

    def test_duplicate_version_rejected(self) -> None:
        """Unique constraint rejects duplicate key versions in the same schema."""
        SecurityKeyFactory(version=10, status=KeyStatus.RETIRED, is_primary=False)

        with pytest.raises(IntegrityError):
            SecurityKeyFactory(version=10, status=KeyStatus.REVOKING, is_primary=False)
