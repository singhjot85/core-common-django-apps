"""
Project-level defaults for scheduling task dispatch.
"""

from core.libraries.swappable_settings import BaseSettings, Settings


class SchedulingSettings(BaseSettings):
    """
    Resolve scheduling defaults from ``CORE_SCHEDULING_SETTINGS``.
    """

    SETTINGS_KEY = "CORE_SCHEDULING_SETTINGS"

    TASK_IDEMPOTENCY_TIMEOUT = Settings(
        default=60 * 60,
        data_type=int,
        help_text="Default timeout for idempotent tasks cache key",
    )
