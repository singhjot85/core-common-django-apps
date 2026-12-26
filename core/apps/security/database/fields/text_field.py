"""
Envelope-encrypted ``TextField`` implementation.
"""

from django.db import models

from core.apps.security.database.fields.base import EncryptedFieldMixin


class EncryptedTextField(EncryptedFieldMixin, models.TextField):
    """
    TextField storing arbitrary UTF-8 plaintext inside a versioned encrypted envelope.
    """
