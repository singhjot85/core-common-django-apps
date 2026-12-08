"""
Default template and UI localization settings for ``core.config.settings.base``.
"""

import os
from pathlib import Path

_CORE_BASE_DIR = Path(__file__).resolve().parent.parent.parent

DEFAULT_LANGUAGE_COOKIE_NAME = "django_language"
DEFAULT_SUPPORTED_LANGUAGES = [
    ("en", "English"),
    ("es", "Español"),
    ("fr", "Français"),
    ("hi", "हिन्दी"),
]
DEFAULT_USE_DB_TEMPLATE_LABELS = True

DEFAULT_TEMPLATE_LABELS_FILES = {
    "users_template_label": os.path.join(
        _CORE_BASE_DIR,
        "libraries",
        "app_settings",
        "fixtures",
        "configuration",
        "users_template_label.json",
    ),
}
