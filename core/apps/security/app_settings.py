"""
Settings definitions for the core security framework.
"""

from core.apps.security.constants import EncryptionAlgorithm, KeyProviderType
from core.libraries.swappable_settings import BaseSettings, Settings


class SecuritySettings(BaseSettings):
    """
    Settings descriptor container for the security framework.

    The shared singleton is instantiated in ``core.apps.security.__init__``.
    """

    SETTINGS_KEY = "CORE_SECURITY_SETTINGS"

    DEFAULT_ALGORITHM: str = Settings(
        default=EncryptionAlgorithm.FERNET,
        data_type=str,
        help_text="Default DEK encryption algorithm (fernet, aes-256-gcm, or aes-256-cbc).",
    )

    KEY_PROVIDER: str = Settings(
        default=KeyProviderType.ENV,
        data_type=str,
        help_text="Active key provider identifier used to wrap and unwrap DEKs.",
    )

    ENV_KEKS: dict[str, str] = Settings(
        default={},
        data_type=dict,
        help_text="Mapping of versioned provider_key_id to base64-encoded KEK material.",
    )

    ACTIVE_KEK_ID: str = Settings(
        default="",
        data_type=str,
        help_text="KEK identifier used when wrapping newly provisioned DEKs.",
    )

    CACHE_TTL_SECONDS: int = Settings(
        default=300,
        data_type=int,
        help_text="Process-local unwrapped DEK cache TTL in seconds.",
    )

    CACHE_MAX_SIZE: int = Settings(
        default=128,
        data_type=int,
        help_text="Maximum number of unwrapped DEK entries cached per process.",
    )

    MIGRATION_BATCH_SIZE: int = Settings(
        default=100,
        data_type=int,
        help_text="Number of rows migrated per eager key revocation batch.",
    )
