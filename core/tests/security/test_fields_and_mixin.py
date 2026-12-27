"""Unit and DB tests for Encrypted* fields and EncryptedFieldModelMixin."""

import datetime

import pytest

from core.apps.integrations import get_credentials_manager_model
from core.apps.integrations.factories import CredentialsManagerFactory
from core.apps.security.database.fields import (
    EncryptedCharField,
    EncryptedDateField,
    EncryptedJSONField,
    EncryptedTextField,
)
from core.apps.security.exceptions import (
    DecryptionError,
    EncryptionError,
    UnsupportedWriteOperationError,
)
from core.apps.security.factories import SecurityKeyFactory
from core.apps.security.services.encryption import EncryptionService

CredentialsManager = get_credentials_manager_model()


class TestEncryptedFieldDeclarations:
    """Verify field configuration, deconstruction, and non-DB guards."""

    def test_char_field_sets_safe_default_max_length(self) -> None:
        """EncryptedCharField defaults max_length to 512 for envelope overhead."""
        field = EncryptedCharField()

        assert field.max_length == 512
        assert field.is_encrypted_field is True

    def test_json_field_deconstruct_tracks_whole_document(self) -> None:
        """whole_document=True is serialized in migrations; default omits it."""
        default_field = EncryptedJSONField()
        whole_field = EncryptedJSONField(whole_document=True)

        assert "whole_document" not in default_field.deconstruct()[3]
        assert whole_field.deconstruct()[3]["whole_document"] is True

    def test_contains_encrypted_value_recurses_json(self) -> None:
        """EncryptedJSONField detects nested envelopes inside dicts and lists."""
        field = EncryptedJSONField()
        fake_env = "enc:v1:fernet:k1:AAAA"

        assert field.contains_encrypted_value({"a": [{"b": fake_env}]}) is True
        assert field.contains_encrypted_value({"a": [{"b": "plain"}]}) is False
        assert field.contains_encrypted_value(None) is False

    def test_encrypt_value_rejects_non_string_for_char_and_text(self) -> None:
        """EncryptedCharField and EncryptedTextField fail closed on non-str inputs."""
        char_field = EncryptedCharField()
        char_field.name = "secret"
        text_field = EncryptedTextField()
        text_field.name = "notes"
        key = SecurityKeyFactory.build()
        instance = CredentialsManagerFactory.build(security_key=key)

        with pytest.raises(EncryptionError):
            char_field.encrypt_value(12345, instance=instance, key=key)

        with pytest.raises(EncryptionError):
            text_field.encrypt_value({"a": 1}, instance=instance, key=key)

    def test_encrypt_value_skips_already_encrypted_envelope(self) -> None:
        """Already-encrypted envelopes are returned untouched (no double encryption)."""
        field = EncryptedCharField()
        field.name = "secret"
        key = SecurityKeyFactory.build()
        instance = CredentialsManagerFactory.build(security_key=key)
        envelope = "enc:v1:fernet:k1:AAAA"

        assert field.encrypt_value(envelope, instance=instance, key=key) == envelope

    def test_decrypt_value_rejects_plaintext_string(self) -> None:
        """Calling decrypt_value on unencrypted text fails closed with DecryptionError."""
        field = EncryptedTextField()
        field.name = "notes"
        key = SecurityKeyFactory.build()
        instance = CredentialsManagerFactory.build(security_key=key)

        with pytest.raises(DecryptionError):
            field.decrypt_value("plain", instance=instance, key=key)

    def test_date_field_round_trip_and_validation(self, monkeypatch) -> None:
        """EncryptedDateField encrypts dates/ISO strings and rejects invalid inputs."""
        field = EncryptedDateField()
        field.name = "date_of_birth"
        assert field.max_length == 512
        assert field.is_encrypted_field is True

        key = SecurityKeyFactory.build()
        instance = CredentialsManagerFactory.build(security_key=key)

        captured: list[str] = []

        def fake_encrypt_leaf(plaintext: str, **kwargs) -> str:
            captured.append(plaintext)
            return f"enc:v1:fernet:k1:{plaintext}"

        def fake_decrypt_leaf(envelope: str, **kwargs) -> str:
            return envelope.removeprefix("enc:v1:fernet:k1:")

        monkeypatch.setattr(
            "core.apps.security.database.fields.date_field.encrypt_leaf",
            fake_encrypt_leaf,
        )
        monkeypatch.setattr(
            "core.apps.security.database.fields.date_field.decrypt_leaf",
            fake_decrypt_leaf,
        )

        assert field.encrypt_value(None, instance=instance, key=key) is None
        assert field.decrypt_value(None, instance=instance, key=key) is None

        envelope = field.encrypt_value(
            datetime.date(1995, 7, 19), instance=instance, key=key
        )
        assert captured[-1] == "1995-07-19"
        assert field.encrypt_value(envelope, instance=instance, key=key) == envelope
        assert field.decrypt_value(
            envelope, instance=instance, key=key
        ) == datetime.date(1995, 7, 19)

        str_envelope = field.encrypt_value("2000-01-02", instance=instance, key=key)
        assert field.decrypt_value(
            str_envelope, instance=instance, key=key
        ) == datetime.date(2000, 1, 2)

        with pytest.raises(EncryptionError):
            field.encrypt_value(
                datetime.datetime(1995, 7, 19, 12, 0), instance=instance, key=key
            )
        with pytest.raises(EncryptionError):
            field.encrypt_value("not-a-date", instance=instance, key=key)
        with pytest.raises(DecryptionError):
            field.decrypt_value("1995-07-19", instance=instance, key=key)
        with pytest.raises(DecryptionError):
            field.decrypt_value("enc:v1:fernet:k1:invalid", instance=instance, key=key)


@pytest.mark.django_db
class TestEncryptedFieldsPersistence:
    """Verify DB storage format, lazy descriptor decrypt, JSON modes, and bulk guards."""

    def test_json_key_by_key_preserves_keys_and_scalar_types(self) -> None:
        """Default EncryptedJSONField encrypts scalar leaves and preserves JSON types."""
        payload = {
            "api_key": "sk_test_123",  # pragma: allowlist secret
            "retries": 3,
            "ratio": 0.75,
            "enabled": True,
            "empty": None,
            "nested": {"tags": ["alpha", 2, False, None]},
        }
        creds = CredentialsManagerFactory(details=payload)

        raw = CredentialsManager.objects.values_list("details", flat=True).get(
            pk=creds.pk
        )
        assert set(raw.keys()) == set(payload.keys())
        assert EncryptionService.is_encrypted(raw["api_key"]) is True
        assert EncryptionService.is_encrypted(raw["retries"]) is True
        assert EncryptionService.is_encrypted(raw["ratio"]) is True
        assert EncryptionService.is_encrypted(raw["enabled"]) is True
        assert raw["empty"] is None
        assert EncryptionService.is_encrypted(raw["nested"]["tags"][0]) is True

        reloaded = CredentialsManager.objects.get(pk=creds.pk)
        assert reloaded.details == payload

    def test_whole_document_json_round_trip(self) -> None:
        """EncryptedJSONField(whole_document=True) stores a single envelope string."""
        field = EncryptedJSONField(whole_document=True)
        field.name = "details"
        key = SecurityKeyFactory()
        instance = CredentialsManagerFactory.build(security_key=key)
        payload = {"token": "abc", "count": 5, "nested": {"ok": True}}

        envelope = field.encrypt_value(payload, instance=instance, key=key)
        assert isinstance(envelope, str)
        assert EncryptionService.is_encrypted(envelope) is True
        assert field.encrypt_value(envelope, instance=instance, key=key) == envelope
        assert field.decrypt_value(envelope, instance=instance, key=key) == payload

    def test_no_double_encryption_on_repeated_save(self) -> None:
        """Re-saving an unchanged encrypted row keeps a single valid envelope."""
        creds = CredentialsManagerFactory(details={"api_key": "once"})
        first_raw = CredentialsManager.objects.values_list("details", flat=True).get(
            pk=creds.pk
        )

        creds.save()
        second_raw = CredentialsManager.objects.values_list("details", flat=True).get(
            pk=creds.pk
        )
        reloaded = CredentialsManager.objects.get(pk=creds.pk)

        assert second_raw == first_raw
        assert reloaded.details == {"api_key": "once"}  # pragma: allowlist secret

    def test_deferred_field_loads_and_decrypts_lazily(self) -> None:
        """Accessing a deferred encrypted field refreshes it and returns plaintext."""
        creds = CredentialsManagerFactory(
            details={"secret": "lazy-value"}  # pragma: allowlist secret
        )
        deferred = CredentialsManager.objects.defer("details").get(pk=creds.pk)

        assert "details" not in deferred.__dict__
        assert deferred.details == {"secret": "lazy-value"}  # pragma: allowlist secret

    def test_partial_update_fields_without_encrypted_field_preserves_ciphertext(
        self,
    ) -> None:
        """Updating a non-encrypted field keeps encrypted data intact."""
        creds = CredentialsManagerFactory(details={"token": "keep-me"})
        creds.name = "twilio"
        creds.save(update_fields=["name"])

        reloaded = CredentialsManager.objects.get(pk=creds.pk)
        assert reloaded.name == "twilio"
        assert reloaded.details == {"token": "keep-me"}

    def test_bulk_create_raises_unsupported_write_error(self) -> None:
        """bulk_create is blocked on models with encrypted fields."""
        obj = CredentialsManagerFactory.build(details={"k": "v"})

        with pytest.raises(UnsupportedWriteOperationError):
            CredentialsManager.objects.bulk_create([obj])

    def test_bulk_update_and_queryset_update_block_encrypted_fields(self) -> None:
        """bulk_update and QuerySet.update reject encrypted fields and security_key."""
        creds = CredentialsManagerFactory(details={"k": "v"})

        with pytest.raises(UnsupportedWriteOperationError):
            CredentialsManager.objects.filter(pk=creds.pk).update(details={"k": "new"})

        with pytest.raises(UnsupportedWriteOperationError):
            CredentialsManager.objects.filter(pk=creds.pk).update(security_key=None)

        with pytest.raises(UnsupportedWriteOperationError):
            CredentialsManager.objects.bulk_update([creds], fields=["details"])
