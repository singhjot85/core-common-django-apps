"""
Model-aware encrypted Django fields backed by schema-local SecurityKeys.

No ambient thread-locals are used: decryption always resolves the owning model
instance's ``security_key`` FK and fails closed on missing keys, revoked keys,
or tampered envelopes.
"""

import json
import typing
from typing import Any

from django.db import models

from core.apps.security.exceptions import DecryptionError, EncryptionError
from core.apps.security.locking import get_schema_and_alias
from core.apps.security.services.encryption import EncryptionService
from core.apps.security.services.key_manager import KeyManager

if typing.TYPE_CHECKING:
    from core.apps.security.models_abstract import AbstractSecurityKey


_DIRTY_ATTR = "_encrypted_dirty_fields"
_CACHE_ATTR = "_encrypted_plain_cache"


class _EncryptedFieldDescriptor:
    """
    Model attribute descriptor that decrypts on read and tracks dirty writes.
    """

    def __init__(self, field: "EncryptedFieldMixin") -> None:
        """
        Bind the descriptor to its owning encrypted field instance.
        """
        self.field = field

    def __get__(
        self, instance: models.Model | None, owner: type[models.Model] | None = None
    ) -> Any:
        """
        Return decrypted plaintext for ``instance``, or the descriptor on the class.
        """
        if instance is None:
            return self
        attname = self.field.attname
        if attname not in instance.__dict__:
            instance.refresh_from_db(fields=[attname])
        raw = instance.__dict__[attname]
        if raw is None:
            return None
        dirty: set[str] = getattr(instance, _DIRTY_ATTR, set())
        if self.field.name in dirty:
            return raw
        return self._read_from_storage(instance, raw)

    def __set__(self, instance: models.Model, value: Any) -> None:
        """
        Store ``value`` on ``instance`` and mark the field dirty for encryption.
        """
        instance.__dict__[self.field.attname] = value
        dirty = instance.__dict__.setdefault(_DIRTY_ATTR, set())
        dirty.add(self.field.name)
        cache = instance.__dict__.get(_CACHE_ATTR)
        if isinstance(cache, dict):
            cache.pop(self.field.attname, None)

    def _read_from_storage(self, instance: models.Model, raw: Any) -> Any:
        """
        Return cached plaintext or decrypt stored ciphertext using the instance key.
        """
        if not self.field.contains_encrypted_value(raw):
            return raw
        key_id = getattr(instance, "security_key_id", None)
        cache: dict[str, tuple[str | None, Any]] = instance.__dict__.setdefault(
            _CACHE_ATTR, {}
        )
        cached = cache.get(self.field.attname)
        cached_key = str(key_id) if key_id is not None else None
        if cached is not None and cached[0] == cached_key:
            return cached[1]
        key = _resolve_instance_key(instance)
        plaintext = self.field.decrypt_value(raw, instance=instance, key=key)
        cache[self.field.attname] = (cached_key, plaintext)
        return plaintext


class EncryptedFieldMixin:
    """
    Shared behavior for model-aware envelope-encrypted Django fields.
    """

    name: str
    attname: str
    model: type[models.Model]
    is_encrypted_field: bool = True

    def contribute_to_class(
        self,
        cls: type[models.Model],
        name: str,
        private_only: bool = False,
    ) -> None:
        """
        Attach the field and install the model-aware decryption descriptor.
        """
        super().contribute_to_class(cls, name, private_only=private_only)  # type: ignore[misc]  # Django mixin
        setattr(cls, self.attname, _EncryptedFieldDescriptor(self))

    def from_db_value(
        self,
        value: Any,
        expression: Any,
        connection: Any,
    ) -> Any:
        """
        Keep raw stored envelopes untouched until the descriptor decrypts them.
        """
        return value

    def contains_encrypted_value(self, value: Any) -> bool:
        """
        Return True when ``value`` contains at least one encrypted envelope.
        """
        return EncryptionService.is_encrypted(value)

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
        Encrypt a scalar string value unless it is ``None`` or already encrypted.
        """
        if value is None:
            return None
        if EncryptionService.is_encrypted(value):
            return value
        if not isinstance(value, str):
            raise EncryptionError(
                f"Field '{self.name}' expects str value for encryption."
            )
        return _encrypt_leaf(
            value,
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
    ) -> Any:
        """
        Decrypt a stored envelope string using the owning instance's key.
        """
        if value is None:
            return None
        if not isinstance(value, str) or not EncryptionService.is_encrypted(value):
            raise DecryptionError(
                f"Field '{self.name}' expected an encrypted envelope string."
            )
        return _decrypt_leaf(
            value,
            instance=instance,
            field_name=self.name,
            key=key,
            using=using,
            key_manager=key_manager,
        )


class EncryptedCharField(EncryptedFieldMixin, models.CharField):
    """
    CharField storing UTF-8 plaintext inside a versioned encrypted envelope.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Ensure sufficient default column width for envelope headers and payloads.
        """
        kwargs.setdefault("max_length", 512)
        super().__init__(*args, **kwargs)


class EncryptedTextField(EncryptedFieldMixin, models.TextField):
    """
    TextField storing arbitrary UTF-8 plaintext inside a versioned envelope.
    """


class EncryptedJSONField(EncryptedFieldMixin, models.JSONField):
    """
    JSONField supporting key-by-key encryption (default) or whole-document mode.

    In key-by-key mode, dict keys stay readable while scalar leaf values
    (``str``, ``int``, ``float``, ``bool``) are encrypted recursively with their
    JSON types preserved on decryption.
    """

    def __init__(self, *args: Any, whole_document: bool = False, **kwargs: Any) -> None:
        """
        Initialize the field with either key-by-key or whole-document encryption.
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
            return _encrypt_leaf(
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
            plaintext = _decrypt_leaf(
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


def _resolve_instance_key(
    instance: models.Model,
    using: str | None = None,
    key_manager: KeyManager | None = None,
) -> "AbstractSecurityKey":
    """
    Resolve the ``SecurityKey`` associated with ``instance``, failing closed.
    """
    key_id = getattr(instance, "security_key_id", None)
    if key_id is None:
        raise DecryptionError(
            f"Cannot decrypt field on {instance._meta.label} without a security_key."
        )
    manager = key_manager if key_manager is not None else KeyManager()
    db_alias = using or instance._state.db
    return manager.get_key_by_id(key_id, using=db_alias)


def _build_field_aad(
    instance: models.Model,
    field_name: str,
    *,
    using: str | None = None,
    json_path: str | None = None,
) -> bytes:
    """
    Construct canonical AAD binding ciphertext to schema, model, field, and path.
    """
    db_alias = using or instance._state.db
    _, schema_name = get_schema_and_alias(db_alias)
    return EncryptionService.build_aad(
        schema=schema_name,
        model=instance._meta.label_lower,
        field=field_name,
        json_path=json_path,
    )


def _encrypt_leaf(
    plaintext: str,
    *,
    instance: models.Model,
    field_name: str,
    key: "AbstractSecurityKey",
    using: str | None = None,
    key_manager: KeyManager | None = None,
    json_path: str | None = None,
) -> str:
    """
    Encrypt one UTF-8 payload string with ``key`` and canonical field AAD.
    """
    manager = key_manager if key_manager is not None else KeyManager()
    db_alias = using or instance._state.db
    raw_dek = manager.get_raw_dek(key, using=db_alias, for_encrypt=True)
    aad = _build_field_aad(instance, field_name, using=db_alias, json_path=json_path)
    return EncryptionService.encrypt(
        plaintext,
        raw_dek=raw_dek,
        key_id=str(key.pk),
        algorithm=key.algorithm,
        aad=aad,
    )


def _decrypt_leaf(
    envelope: str,
    *,
    instance: models.Model,
    field_name: str,
    key: "AbstractSecurityKey",
    using: str | None = None,
    key_manager: KeyManager | None = None,
    json_path: str | None = None,
) -> str:
    """
    Decrypt one envelope string with ``key`` and verify its bindings and AAD.
    """
    manager = key_manager if key_manager is not None else KeyManager()
    db_alias = using or instance._state.db
    raw_dek = manager.get_raw_dek(key, using=db_alias, for_encrypt=False)
    aad = _build_field_aad(instance, field_name, using=db_alias, json_path=json_path)
    return EncryptionService.decrypt(
        envelope,
        raw_dek=raw_dek,
        expected_key_id=str(key.pk),
        expected_algorithm=key.algorithm,
        aad=aad,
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
    return _encrypt_leaf(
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
    plaintext = _decrypt_leaf(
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


__all__ = [
    "EncryptedCharField",
    "EncryptedFieldMixin",
    "EncryptedJSONField",
    "EncryptedTextField",
]
