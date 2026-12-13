"""
Reusable validation helpers for files and model fields.
"""

import os
from collections.abc import Iterable

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


def validate_file_extension(file_obj, allowed_extensions: Iterable[str]) -> None:
    """
    Validate that ``file_obj`` has an extension in ``allowed_extensions``.

    Args:
        file_obj: Uploaded/stored Django file object with a ``name`` attribute.
        allowed_extensions: Iterable of allowed extensions (e.g. ``[".png", ".svg"]``).

    Raises:
        ValidationError: If the file extension is missing or not permitted.
    """
    normalized = {
        ext.lower() if ext.startswith(".") else f".{ext.lower()}"
        for ext in allowed_extensions
    }
    ext = os.path.splitext(getattr(file_obj, "name", "") or "")[1]
    if not ext or ext.lower() not in normalized:
        raise ValidationError(
            _("Unsupported file type '%(ext)s'. Allowed types: %(allowed)s."),
            code="invalid_file_extension",
            params={
                "ext": ext or "<none>",
                "allowed": ", ".join(sorted(normalized)),
            },
        )
