"""
Envelope-encrypted ``DateField`` implementation backed by a ``CharField`` column.
"""

import datetime
import typing
from typing import Any

from django.db import models

from core.apps.security.database.fields.base import (
    EncryptedFieldMixin,
    decrypt_leaf,
    encrypt_leaf,
)
from core.apps.security.exceptions import DecryptionError, EncryptionError
from core.apps.security.services.encryption import EncryptionService
from core.apps.security.services.key_manager import KeyManager

if typing.TYPE_CHECKING:
    from core.apps.security.models_abstract import AbstractSecurityKey


class EncryptedDateField(EncryptedFieldMixin, models.CharField):
    """
    Store a ``datetime.date`` as an ISO-8601 string inside an encrypted envelope.

    Uses a ``CharField`` column (default ``max_length=512``) because PostgreSQL
    stores the versioned ciphertext envelope rather than a raw SQL ``DATE``.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Ensure sufficient default column width for envelope headers and payloads.
        """
        kwargs.setdefault("max_length", 512)
        super().__init__(*args, **kwargs)

    def encrypt_value(
        self,
        value: Any,
        *,
        instance: models.Model,
        key: "AbstractSecurityKey",
        using: str | None = None,
        key_manager: KeyManager | None = None,
    ) -> Any:
        """
        Encrypt a ``datetime.date`` or ISO-8601 date string as an envelope.

        Args:
            value (Any): Date object, ``YYYY-MM-DD`` string, existing envelope, or ``None``.
            instance (models.Model): Owning model instance.
            key (AbstractSecurityKey): Active primary DEK used for encryption.
            using (str, optional): Database alias.
            key_manager (KeyManager, optional): Optional explicit key manager.

        Returns:
            str | None: Versioned encrypted envelope, or ``None``.

        Raises:
            EncryptionError: Value is neither a ``date`` nor a valid ISO-8601 date string.
        """
        if value is None:
            return None

        if EncryptionService.is_encrypted(value):
            return value

        normalized = _coerce_date(value, self.name)
        return encrypt_leaf(
            normalized.isoformat(),
            instance=instance,
            field_name=self.name,
            key=key,
            using=using,
            key_manager=key_manager,
        )

    def decrypt_value(
        self,
        value: Any,
        *,
        instance: models.Model,
        key: "AbstractSecurityKey",
        using: str | None = None,
        key_manager: KeyManager | None = None,
    ) -> datetime.date | None:
        """
        Decrypt a stored envelope string and parse it back to ``datetime.date``.

        Args:
            value (Any): Stored ciphertext envelope or ``None``.
            instance (models.Model): Owning model instance.
            key (AbstractSecurityKey): DEK referenced by ``instance.security_key``.
            using (str, optional): Database alias.
            key_manager (KeyManager, optional): Optional explicit key manager.

        Returns:
            datetime.date | None: Decrypted calendar date, or ``None``.

        Raises:
            DecryptionError: Stored value is not a valid envelope or ISO-8601 date.
        """
        if value is None:
            return None

        if not isinstance(value, str) or not EncryptionService.is_encrypted(value):
            raise DecryptionError(
                f"Field '{self.name}' expected an encrypted envelope string."
            )

        plaintext = decrypt_leaf(
            value,
            instance=instance,
            field_name=self.name,
            key=key,
            using=using,
            key_manager=key_manager,
        )
        try:
            return datetime.date.fromisoformat(plaintext)
        except ValueError as exc:
            raise DecryptionError(
                f"Field '{self.name}' decrypted payload is not a valid ISO-8601 date."
            ) from exc


def _coerce_date(value: Any, field_name: str) -> datetime.date:
    """
    Normalize a ``date`` (excluding ``datetime``) or ISO-8601 string to ``date``.
    """
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value

    if isinstance(value, str):
        try:
            return datetime.date.fromisoformat(value)
        except ValueError as exc:
            raise EncryptionError(
                f"Field '{field_name}' expects a date or ISO-8601 YYYY-MM-DD string."
            ) from exc

    raise EncryptionError(
        f"Field '{field_name}' expects a date or ISO-8601 YYYY-MM-DD string."
    )
