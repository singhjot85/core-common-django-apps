"""Unit tests for multi-algorithm envelope encryption in EncryptionService."""

import base64
import os

import pytest

from core.apps.security.constants import ENVELOPE_PREFIX, EncryptionAlgorithm
from core.apps.security.exceptions import (
    DecryptionError,
    EncryptionError,
    UnsupportedAlgorithmError,
)
from core.apps.security.services.encryption import EncryptionService

ALGORITHMS_WITH_AAD = (
    EncryptionAlgorithm.AES_256_GCM,
    EncryptionAlgorithm.AES_256_CBC,
)


def _random_dek() -> bytes:
    """Return a fresh random 32-byte Data Encryption Key."""
    return os.urandom(32)


def _tamper_envelope(envelope: str) -> str:
    """Flip a byte inside the base64 payload of a versioned envelope."""
    parsed = EncryptionService.parse_envelope(envelope)
    raw = bytearray(base64.urlsafe_b64decode(parsed.token.encode("ascii")))
    raw[-1] ^= 0xFF
    tampered_token = base64.urlsafe_b64encode(bytes(raw)).decode("ascii")
    return f"{ENVELOPE_PREFIX}:{parsed.algorithm}:{parsed.key_id}:{tampered_token}"


class TestEncryptionService:
    """Verify envelope format, algorithms, tamper detection, and error handling."""

    @pytest.mark.parametrize(
        "algorithm",
        [
            EncryptionAlgorithm.FERNET,
            EncryptionAlgorithm.AES_256_GCM,
            EncryptionAlgorithm.AES_256_CBC,
        ],
    )
    def test_encrypt_decrypt_round_trip(self, algorithm: str) -> None:
        """Each supported algorithm round-trips UTF-8 plaintext with its envelope tag."""
        raw_dek = _random_dek()
        aad = EncryptionService.build_aad(
            schema="tenant_a", model="integrations.credentialsmanager", field="details"
        )
        plaintext = "secret-value-utf8-✓"

        envelope = EncryptionService.encrypt(
            plaintext,
            raw_dek=raw_dek,
            key_id="key-1",
            algorithm=algorithm,
            aad=aad,
        )
        decrypted = EncryptionService.decrypt(
            envelope,
            raw_dek=raw_dek,
            expected_key_id="key-1",
            expected_algorithm=algorithm,
            aad=aad,
        )

        assert EncryptionService.is_encrypted(envelope) is True
        assert envelope.startswith(f"{ENVELOPE_PREFIX}:{algorithm}:key-1:")
        assert decrypted == plaintext

    def test_encrypt_defaults_to_fernet(self) -> None:
        """Omitting algorithm produces a Fernet envelope by default."""
        raw_dek = _random_dek()

        envelope = EncryptionService.encrypt("hello", raw_dek=raw_dek, key_id="k1")
        parsed = EncryptionService.parse_envelope(envelope)

        assert parsed.algorithm == EncryptionAlgorithm.FERNET
        assert parsed.version == "v1"
        assert parsed.key_id == "k1"

    @pytest.mark.parametrize(
        "algorithm",
        [
            EncryptionAlgorithm.FERNET,
            EncryptionAlgorithm.AES_256_GCM,
            EncryptionAlgorithm.AES_256_CBC,
        ],
    )
    def test_decrypt_with_wrong_key_raises(self, algorithm: str) -> None:
        """Decrypting with a different DEK fails closed with DecryptionError."""
        envelope = EncryptionService.encrypt(
            "top-secret",
            raw_dek=_random_dek(),
            key_id="key-1",
            algorithm=algorithm,
        )

        with pytest.raises(DecryptionError):
            EncryptionService.decrypt(envelope, raw_dek=_random_dek())

    @pytest.mark.parametrize(
        "algorithm",
        [
            EncryptionAlgorithm.FERNET,
            EncryptionAlgorithm.AES_256_GCM,
            EncryptionAlgorithm.AES_256_CBC,
        ],
    )
    def test_decrypt_with_tampered_ciphertext_raises(self, algorithm: str) -> None:
        """Modifying ciphertext bytes causes authentication failure."""
        raw_dek = _random_dek()
        envelope = EncryptionService.encrypt(
            "integrity-check",
            raw_dek=raw_dek,
            key_id="key-1",
            algorithm=algorithm,
        )
        tampered = _tamper_envelope(envelope)

        with pytest.raises(DecryptionError):
            EncryptionService.decrypt(tampered, raw_dek=raw_dek)

    @pytest.mark.parametrize("algorithm", ALGORITHMS_WITH_AAD)
    def test_decrypt_with_wrong_aad_raises(self, algorithm: str) -> None:
        """AES-GCM and AES-CBC EtM reject ciphertext when AAD does not match."""
        raw_dek = _random_dek()
        aad = EncryptionService.build_aad(
            schema="tenant_a", model="app.model", field="secret", json_path="api_key"
        )
        wrong_aad = EncryptionService.build_aad(
            schema="tenant_b", model="app.model", field="secret", json_path="api_key"
        )
        envelope = EncryptionService.encrypt(
            "bound-secret",
            raw_dek=raw_dek,
            key_id="key-1",
            algorithm=algorithm,
            aad=aad,
        )

        with pytest.raises(DecryptionError):
            EncryptionService.decrypt(envelope, raw_dek=raw_dek, aad=wrong_aad)

    def test_encrypt_unsupported_algorithm_raises(self) -> None:
        """Requesting an unknown algorithm fails with UnsupportedAlgorithmError."""
        with pytest.raises(UnsupportedAlgorithmError):
            EncryptionService.encrypt(
                "data",
                raw_dek=_random_dek(),
                key_id="key-1",
                algorithm="rot13",
            )

    def test_parse_envelope_unsupported_algorithm_raises(self) -> None:
        """Parsing an envelope tagged with an unknown algorithm fails closed."""
        with pytest.raises(UnsupportedAlgorithmError):
            EncryptionService.parse_envelope(f"{ENVELOPE_PREFIX}:xor:key-1:AAAA")

    @pytest.mark.parametrize(
        "bad_envelope",
        [
            "plaintext",
            "enc:v2:fernet:key-1:AAAA",
            "enc:v1:fernet:key-1",
            "enc:v1:fernet::AAAA",
            "enc:v1:fernet:key-1:",
        ],
    )
    def test_parse_malformed_envelope_raises(self, bad_envelope: str) -> None:
        """Malformed envelope strings raise DecryptionError."""
        with pytest.raises(DecryptionError):
            EncryptionService.parse_envelope(bad_envelope)

    def test_decrypt_mismatched_key_id_binding_raises(self) -> None:
        """Envelope key_id mismatch against expected_key_id fails closed."""
        raw_dek = _random_dek()
        envelope = EncryptionService.encrypt("data", raw_dek=raw_dek, key_id="key-1")

        with pytest.raises(DecryptionError, match="does not match"):
            EncryptionService.decrypt(
                envelope,
                raw_dek=raw_dek,
                expected_key_id="key-2",
            )

    def test_decrypt_mismatched_algorithm_binding_raises(self) -> None:
        """Envelope algorithm mismatch against expected_algorithm fails closed."""
        raw_dek = _random_dek()
        envelope = EncryptionService.encrypt(
            "data",
            raw_dek=raw_dek,
            key_id="key-1",
            algorithm=EncryptionAlgorithm.FERNET,
        )

        with pytest.raises(DecryptionError, match="algorithm"):
            EncryptionService.decrypt(
                envelope,
                raw_dek=raw_dek,
                expected_algorithm=EncryptionAlgorithm.AES_256_GCM,
            )

    def test_invalid_dek_length_and_empty_key_id_raise(self) -> None:
        """Short DEKs and empty key_id are rejected before encryption."""
        with pytest.raises(EncryptionError):
            EncryptionService.encrypt("data", raw_dek=b"short", key_id="key-1")

        with pytest.raises(EncryptionError):
            EncryptionService.encrypt("data", raw_dek=_random_dek(), key_id="")

    def test_build_aad_is_canonical_and_includes_optional_json_path(self) -> None:
        """Canonical AAD differs when json_path is present and stays deterministic."""
        base_aad = EncryptionService.build_aad(
            schema="public", model="m", field="details"
        )
        nested_aad = EncryptionService.build_aad(
            schema="public", model="m", field="details", json_path="auth.token"
        )

        assert base_aad == EncryptionService.build_aad(
            schema="public", model="m", field="details"
        )
        assert base_aad != nested_aad
        assert b'"json_path":"auth.token"' in nested_aad

    def test_is_encrypted_detects_versioned_prefix(self) -> None:
        """is_encrypted returns True only for strings beginning with enc:v1:."""
        raw_dek = _random_dek()
        envelope = EncryptionService.encrypt("x", raw_dek=raw_dek, key_id="k1")

        assert EncryptionService.is_encrypted(envelope) is True
        assert EncryptionService.is_encrypted("plain") is False
        assert EncryptionService.is_encrypted(123) is False
        assert EncryptionService.is_encrypted(None) is False
