"""
Envelope-encrypted ``JSONField`` supporting key-by-key and whole-document modes.
"""

import json
import typing
from typing import Any

from django.db import models

from core.apps.security.database.fields.base import (
    EncryptedFieldMixin,
    decrypt_leaf,
    encrypt_leaf,
)
from core.apps.security.exceptions import DecryptionError
from core.apps.security.services.encryption import EncryptionService
from core.apps.security.services.key_manager import KeyManager

if typing.TYPE_CHECKING:
    from core.apps.security.models_abstract import AbstractSecurityKey


class EncryptedJSONField(EncryptedFieldMixin, models.JSONField):
    """
    JSONField supporting key-by-key encryption (default) or whole-document mode.

    In key-by-key mode, dict keys stay readable while scalar leaf values
    (``str``, ``int``, ``float``, ``bool``) are encrypted recursively with their
    JSON types preserved on decryption. When ``whole_document=True``, the entire
    serialized JSON payload is stored as a single encrypted envelope string.
    """

    def __init__(self, *args: Any, whole_document: bool = False, **kwargs: Any) -> None:
        """
        Initialize the field with either key-by-key or whole-document encryption.

        Args:
            whole_document (bool, optional): Encrypt the full serialized JSON
                document as one envelope when True. Defaults to False.
        """
        self.whole_document = whole_document
        super().__init__(*args, **kwargs)

    def deconstruct(self) -> tuple[str, str, list[Any], dict[str, Any]]:
        """
        Include ``whole_document`` in migration serialization when enabled.
        """
        name, path, args, kwargs = super().deconstruct()
        if self.whole_document:
            kwargs["whole_document"] = True
        return name, path, args, kwargs

    def contains_encrypted_value(self, value: Any) -> bool:
        """
        Return True when ``value`` is or recursively contains an envelope string.
        """
        return _json_contains_envelope(value)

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
        Encrypt a JSON value either as one envelope or recursively by leaf.
        """
        if value is None:
            return None

        manager = key_manager if key_manager is not None else KeyManager()

        if self.whole_document:
            if EncryptionService.is_encrypted(value):
                return value
            serialized = json.dumps(value, separators=(",", ":"), sort_keys=True)
            return encrypt_leaf(
                serialized,
                instance=instance,
                field_name=self.name,
                key=key,
                using=using,
                key_manager=manager,
            )

        return _encrypt_json_node(
            value,
            path="",
            instance=instance,
            field_name=self.name,
            key=key,
            using=using,
            key_manager=manager,
        )

    def decrypt_value(
        self,
        value: Any,
        *,
        instance: models.Model,
        key: "AbstractSecurityKey",
        using: str | None = None,
        key_manager: KeyManager | None = None,
    ) -> Any:
        """
        Decrypt a JSON value from either a whole-document envelope or leaf tree.
        """
        if value is None:
            return None

        manager = key_manager if key_manager is not None else KeyManager()

        if self.whole_document:
            if not isinstance(value, str) or not EncryptionService.is_encrypted(value):
                raise DecryptionError(
                    f"Field '{self.name}' expected a whole-document encrypted envelope."
                )
            plaintext = decrypt_leaf(
                value,
                instance=instance,
                field_name=self.name,
                key=key,
                using=using,
                key_manager=manager,
            )
            return _parse_json_payload(plaintext, self.name)

        return _decrypt_json_node(
            value,
            path="",
            instance=instance,
            field_name=self.name,
            key=key,
            using=using,
            key_manager=manager,
        )


def _json_contains_envelope(value: Any) -> bool:
    """
    Recursively detect whether a JSON value contains an encrypted envelope.
    """
    if EncryptionService.is_encrypted(value):
        return True

    if isinstance(value, dict):
        return any(_json_contains_envelope(item) for item in value.values())

    if isinstance(value, list):
        return any(_json_contains_envelope(item) for item in value)

    return False


def _encrypt_json_node(
    node: Any,
    *,
    path: str,
    instance: models.Model,
    field_name: str,
    key: "AbstractSecurityKey",
    using: str | None,
    key_manager: KeyManager,
) -> Any:
    """
    Recursively encrypt JSON scalar leaves while keeping dict keys readable.
    """
    if node is None:
        return None

    if isinstance(node, dict):
        return {
            str(k): _encrypt_json_node(
                v,
                path=f"{path}.{k}" if path else str(k),
                instance=instance,
                field_name=field_name,
                key=key,
                using=using,
                key_manager=key_manager,
            )
            for k, v in node.items()
        }

    if isinstance(node, list):
        return [
            _encrypt_json_node(
                item,
                path=f"{path}[{idx}]",
                instance=instance,
                field_name=field_name,
                key=key,
                using=using,
                key_manager=key_manager,
            )
            for idx, item in enumerate(node)
        ]

    if EncryptionService.is_encrypted(node):
        return node

    serialized = json.dumps(node, separators=(",", ":"))
    return encrypt_leaf(
        serialized,
        instance=instance,
        field_name=field_name,
        key=key,
        using=using,
        key_manager=key_manager,
        json_path=path,
    )


def _decrypt_json_node(
    node: Any,
    *,
    path: str,
    instance: models.Model,
    field_name: str,
    key: "AbstractSecurityKey",
    using: str | None,
    key_manager: KeyManager,
) -> Any:
    """
    Recursively decrypt JSON envelope leaves back to their original scalar types.
    """
    if node is None:
        return None

    if isinstance(node, dict):
        return {
            str(k): _decrypt_json_node(
                v,
                path=f"{path}.{k}" if path else str(k),
                instance=instance,
                field_name=field_name,
                key=key,
                using=using,
                key_manager=key_manager,
            )
            for k, v in node.items()
        }

    if isinstance(node, list):
        return [
            _decrypt_json_node(
                item,
                path=f"{path}[{idx}]",
                instance=instance,
                field_name=field_name,
                key=key,
                using=using,
                key_manager=key_manager,
            )
            for idx, item in enumerate(node)
        ]

    if not EncryptionService.is_encrypted(node):
        return node

    plaintext = decrypt_leaf(
        node,
        instance=instance,
        field_name=field_name,
        key=key,
        using=using,
        key_manager=key_manager,
        json_path=path,
    )
    return _parse_json_payload(plaintext, field_name)


def _parse_json_payload(plaintext: str, field_name: str) -> Any:
    """
    Decode decrypted JSON text, raising ``DecryptionError`` on invalid JSON.
    """
    try:
        return json.loads(plaintext)
    except (TypeError, ValueError) as exc:
        raise DecryptionError(
            f"Decrypted JSON payload for field '{field_name}' is invalid."
        ) from exc
