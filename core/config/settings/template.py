"""
Default template and UI localization settings for ``core.config.settings.base``.
"""

import os
from pathlib import Path

_CORE_APP_DIR = os.path.join(
    Path(__file__).resolve().parent.parent.parent,
    "apps",
)

DEFAULT_LANGUAGE_COOKIE_NAME = "django_language"
DEFAULT_SUPPORTED_LANGUAGES = [
    ("en", "English"),
    ("es", "Español"),
    ("fr", "Français"),
    ("hi", "हिन्दी"),
]

DEFAULT_TEMPLATE_LABELS_FILES = {
    "users_template_label": os.path.join(
        _CORE_APP_DIR,
        "configurations",
        "fixtures",
        "configuration",
        "users_template_label.json",
    ),
}
