"""
App-level settings descriptors for ``core.libraries.rules_engine``.

Host projects may override values via ``settings.RULES_ENGINE_SETTINGS``.
The settings class is intentionally not instantiated here; callers use
``runtime.get_rules_engine_settings()``.
"""

from __future__ import annotations

from core.libraries.swappable_settings.base_settings import BaseSettings
from core.libraries.swappable_settings.types.settings import Settings


class RulesEngineSettings(BaseSettings):
    """
    Configuration descriptors for the Django rules engine integration.

    Overrides are read from ``settings.RULES_ENGINE_SETTINGS``.
    """

    SETTINGS_KEY = "RULES_ENGINE_SETTINGS"

    COMPILED_CACHE_MAX_SIZE = Settings(
        default=128,
        data_type=int,
        help_text="Maximum entries kept in the process-local LRU compiled-plan cache.",
    )
    MAX_DRY_RUN_PAYLOAD_BYTES = Settings(
        default=131072,
        data_type=int,
        help_text="Maximum UTF-8 byte size allowed for authoring dry-run payloads.",
    )
    MAX_SNAPSHOT_BYTES = Settings(
        default=524288,
        data_type=int,
        help_text="Maximum UTF-8 byte size allowed for rule definition JSON snapshots.",
    )
