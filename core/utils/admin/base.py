"""
Common base class for Django model admins across core applications.
"""

from django.contrib import admin
from django.db import models

from core.apps.security.admin_mixins import EncryptedFieldAdminMixin
from core.libraries.admin_settings.mixins import FileDownloadAdminMixin, ReadOnlyMixin
from core.libraries.admin_settings.widgets import JSONWidget


class CoreAdminBase(
    FileDownloadAdminMixin,
    EncryptedFieldAdminMixin,
    ReadOnlyMixin,
    admin.ModelAdmin,
):
    """
    Apply file-download, encrypted-field, per-model read-only, and JSON widgets.

    Composes:
    - ``FileDownloadAdminMixin``: permission-gated ``FileResponse`` download
      endpoint for every concrete ``FileField`` declared on the model.
    - ``EncryptedFieldAdminMixin``: automatic permission-gated decrypt/encrypt
      widgets for every ``EncryptedFieldMixin`` field declared on the model.
    - ``ReadOnlyMixin``: per-model access policy driven by ``admin_settings``.
    - ``JSONWidget`` default for plain ``models.JSONField`` columns.
    """

    formfield_overrides = {
        models.JSONField: {"widget": JSONWidget},
    }
