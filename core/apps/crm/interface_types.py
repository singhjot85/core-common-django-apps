"""
Configuration interface types for ``core.apps.crm``.
"""

from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _


class CRMInterfaceTypeChoices(TextChoices):
    """
    Interface types contributed by the CRM app.
    """

    CRM_CONFIGURATION = "crm_configuration", _("CRM Configuration")
    OCR_CONFIGURATION = "ocr_configuration", _("OCR Configuration")
