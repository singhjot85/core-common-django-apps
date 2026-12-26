"""
Envelope-encrypted ``CharField`` implementation.
"""

from typing import Any

from django.db import models

from core.apps.security.database.fields.base import EncryptedFieldMixin


class EncryptedCharField(EncryptedFieldMixin, models.CharField):
    """
    CharField storing UTF-8 plaintext inside a versioned encrypted envelope.

    Defaults ``max_length`` to ``512`` so envelope headers, key UUIDs, and
    base64 ciphertext fit safely without caller boilerplate.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Ensure sufficient default column width for envelope headers and payloads.
        """
        kwargs.setdefault("max_length", 512)
        super().__init__(*args, **kwargs)
