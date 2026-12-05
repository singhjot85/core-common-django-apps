"""
Template and UI localization settings loaded when ``ENABLE_PROJECT_TEMPLATES`` is enabled.
"""

import os
from pathlib import Path

_CORE_APP_DIR = os.path.join(
    Path(__file__).resolve().parent.parent.parent,
    "apps",
)

TEMPLATE_LABELS_FILES = {
    "users_template_label": os.path.join(
        _CORE_APP_DIR,
        "configurations",
        "fixtures",
        "configuration",
        "users_template_label.json",
    ),
}
