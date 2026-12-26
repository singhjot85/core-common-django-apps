"""
Enumerations and cryptographic constants for the core security framework.

Defines lifecycle states, provider types, encryption algorithms, envelope
formatting constants, key/nonce sizes, and advisory lock scoping constants
used across providers, encryption algorithms, and key management services.
"""

from django.db import models


class KeyStatus(models.TextChoices):
    """
    Lifecycle states for a schema-local Data Encryption Key (DEK).

    State flow:
        ACTIVE -> RETIRED -> REVOKING -> REVOKED
        ACTIVE -> REVOKING -> REVOKED
    """

    ACTIVE = "ACTIVE", "Active"
    RETIRED = "RETIRED", "Retired"
    REVOKING = "REVOKING", "Revoking"
    REVOKED = "REVOKED", "Revoked"


class KeyProviderType(models.TextChoices):
    """
    Supported Key Encryption Key (KEK) provider backends.

    ``ENV`` is active for local/environment-backed key wrapping. ``AWS_KMS`` is
    reserved for the external KMS adapter; requesting it fails closed until an
    adapter class is registered in ``core.apps.security.registry``.
    """

    ENV = "ENV", "Environment"
    AWS_KMS = "AWS_KMS", "AWS KMS"


class EncryptionAlgorithm(models.TextChoices):
    """
    Supported symmetric encryption algorithms for envelope encryption.

    ``FERNET`` is the local/dev default. ``AES_256_GCM`` and ``AES_256_CBC``
    (authenticated Encrypt-then-MAC) are optional opt-ins stored per key row.
    """

    FERNET = "fernet", "Fernet (AES-128-CBC + HMAC-SHA256)"
    AES_256_GCM = "aes-256-gcm", "AES-256-GCM"
    AES_256_CBC = "aes-256-cbc", "AES-256-CBC (PKCS7 + HMAC-SHA256)"


# Versioned ciphertext envelope format: enc:v1:<algorithm>:<key_id>:<b64_payload>
ENVELOPE_VERSION = "v1"
ENVELOPE_PREFIX = f"enc:{ENVELOPE_VERSION}"

# Environment KEK provider wrapped-DEK format: env:v1:<provider_key_id>:<b64_payload>
ENV_WRAP_PREFIX = "env:v1"

# Symmetric key and authentication material lengths (in bytes unless noted).
DEK_BYTES = 32
KEK_BYTES = 32
GCM_NONCE_BYTES = 12
CBC_IV_BYTES = 16
CBC_BLOCK_BITS = 128
HMAC_BYTES = 32
AAD_LENGTH_PREFIX_BYTES = 4

# Namespace prefix for SHA-256-derived PostgreSQL advisory lock IDs.
ADVISORY_LOCK_NAMESPACE = "core.apps.security:key-lifecycle"
