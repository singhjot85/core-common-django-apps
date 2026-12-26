"""
Abstract swappable model for schema-local Data Encryption Keys.
"""

from typing import ClassVar

from django.db import models
from django.db.models import Q

from core.apps.security.constants import (
    EncryptionAlgorithm,
    KeyProviderType,
    KeyStatus,
)
from core.apps.security.exceptions import InvalidKeyTransitionError
from core.utils.models import BaseModel

ALLOWED_KEY_TRANSITIONS: dict[str, frozenset[str]] = {
    KeyStatus.ACTIVE: frozenset({KeyStatus.RETIRED, KeyStatus.REVOKING}),
    KeyStatus.RETIRED: frozenset({KeyStatus.REVOKING}),
    KeyStatus.REVOKING: frozenset({KeyStatus.REVOKED}),
    KeyStatus.REVOKED: frozenset(),
}


class AbstractSecurityKey(BaseModel):
    """
    Store a wrapped Data Encryption Key and its lifecycle metadata per schema.

    Database constraints enforce at most one primary key per schema and tie
    ``status='ACTIVE'`` strictly to ``is_primary=True``.
    """

    ALLOWED_TRANSITIONS: ClassVar[dict[str, frozenset[str]]] = ALLOWED_KEY_TRANSITIONS

    encrypted_key = models.TextField(
        help_text="Provider-wrapped DEK material. Never store plaintext keys.",
    )
    provider = models.CharField(
        max_length=32,
        choices=KeyProviderType.choices,
        default=KeyProviderType.ENV,
        help_text="Key provider identifier used to wrap this DEK.",
    )
    provider_key_id = models.CharField(
        max_length=128,
        help_text="Versioned KEK identifier within the configured provider.",
    )
    version = models.PositiveIntegerField(
        unique=True,
        help_text="Monotonic key version within this database schema.",
    )
    algorithm = models.CharField(
        max_length=32,
        choices=EncryptionAlgorithm.choices,
        default=EncryptionAlgorithm.FERNET,
        help_text="Symmetric encryption algorithm bound to this DEK.",
    )
    is_primary = models.BooleanField(
        default=False,
        help_text="True only for the single ACTIVE key used for new encryptions.",
    )
    status = models.CharField(
        max_length=16,
        choices=KeyStatus.choices,
        default=KeyStatus.ACTIVE,
        db_index=True,
        help_text="Current lifecycle state of the DEK.",
    )
    retired_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the key transitioned out of ACTIVE.",
    )
    revoked_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when revocation completed and decryption was disabled.",
    )

    class Meta:
        abstract = True
        ordering = ("-version",)
        permissions = [
            ("decrypt_encrypted_fields", "Can decrypt encrypted fields in admin"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["is_primary"],
                condition=Q(is_primary=True),
                name="%(app_label)s_%(class)s_single_primary",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status=KeyStatus.ACTIVE, is_primary=True)
                    | (~Q(status=KeyStatus.ACTIVE) & Q(is_primary=False))
                ),
                name="%(app_label)s_%(class)s_active_iff_primary",
            ),
        ]

    def __str__(self) -> str:
        """
        Return a readable identifier without exposing key material.
        """
        return f"SecurityKey v{self.version} ({self.status}, {self.algorithm})"

    @property
    def can_encrypt(self) -> bool:
        """
        Return True only when this key is active and designated primary.
        """
        return self.status == KeyStatus.ACTIVE and self.is_primary

    @property
    def can_decrypt(self) -> bool:
        """
        Return True for any non-revoked key so existing ciphertext remains readable.
        """
        return self.status != KeyStatus.REVOKED

    def validate_transition(self, target_status: str) -> None:
        """
        Raise ``InvalidKeyTransitionError`` if moving to ``target_status`` is forbidden.
        """
        allowed = self.ALLOWED_TRANSITIONS.get(self.status, frozenset())
        if target_status not in allowed:
            raise InvalidKeyTransitionError(
                f"Cannot transition SecurityKey v{self.version} "
                f"from {self.status} to {target_status}."
            )
