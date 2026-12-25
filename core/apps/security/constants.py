"""
Enumerations and constants for the core security framework.
"""

from django.db import models


class KeyStatus(models.TextChoices):
    """
    Lifecycle states for a schema-local Data Encryption Key.
    """

    ACTIVE = "ACTIVE", "Active"
    RETIRED = "RETIRED", "Retired"
    REVOKING = "REVOKING", "Revoking"
    REVOKED = "REVOKED", "Revoked"


class KeyProviderType(models.TextChoices):
    """
    Supported Key Encryption Key provider backends.
    """

    ENV = "ENV", "Environment"


class EncryptionAlgorithm(models.TextChoices):
    """
    Supported symmetric encryption algorithms for envelope encryption.
    """

    FERNET = "fernet", "Fernet (AES-128-CBC + HMAC-SHA256)"
    AES_256_GCM = "aes-256-gcm", "AES-256-GCM"
    AES_256_CBC = "aes-256-cbc", "AES-256-CBC (PKCS7 + HMAC-SHA256)"


ENVELOPE_VERSION = "v1"
ENVELOPE_PREFIX = f"enc:{ENVELOPE_VERSION}"
