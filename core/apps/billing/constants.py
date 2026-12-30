"""
Choices shared by billing models and future API serializers.
"""

from django.db import models
from django.utils.translation import gettext_lazy as _


class BillingDocumentType(models.TextChoices):
    """
    Identify whether a billing document is an invoice or receipt.
    """

    INVOICE = "invoice", _("Invoice")
    RECEIPT = "receipt", _("Receipt")


class BillingTemplateInterfaceType(models.TextChoices):
    """
    Identify whether a billing template is a base layout, invoice, or receipt.
    """

    BASE_TEMPLATE = "base_template", _("Base Template")
    INVOICE = "invoice", _("Invoice")
    RECEIPT = "receipt", _("Receipt")


class BillingEmailTemplateInterfaceTypeChoices(models.TextChoices):
    """
    Email template interface types contributed by ``core.apps.billing``.

    Registered into ``core.apps.communications.constants.EmailTemplateInterfaceTypeChoices``
    during ``BillingConfig.ready()``.
    """

    INVOICE = "invoice", _("Invoice")
    RECEIPT = "receipt", _("Receipt")


class BillingPartyType(models.TextChoices):
    """
    Hint which role a saved party is commonly used for.
    """

    ISSUER = "issuer", _("Issuer")
    RECIPIENT = "recipient", _("Recipient")
    BOTH = "both", _("Both")


class BillingTaxIdScheme(models.TextChoices):
    """
    List supported tax identity schemes for saved parties.
    """

    GSTIN = "GSTIN", _("GSTIN")
    PAN = "PAN", _("PAN")
    VAT = "VAT", _("VAT")
    EIN = "EIN", _("EIN")
    OTHER = "OTHER", _("Other")


class BillingRenderStatus(models.TextChoices):
    """
    Track PDF rendering without changing issued financial content.
    """

    PENDING = "pending", _("Pending")
    READY = "ready", _("Ready")
    FAILED = "failed", _("Failed")


class BillingInvoiceStatus(models.TextChoices):
    """
    Describe an invoice's lifecycle state.
    """

    DRAFT = "draft", _("Draft")
    ISSUED = "issued", _("Issued")
    VOID = "void", _("Void")


BILLING_TAX_RATE_IMMUTABLE_FIELDS = (
    "issuer_id",
    "name",
    "tax_type",
    "rate",
    "country",
    "valid_from",
)

BILLING_DOCUMENT_WRITABLE_AFTER_ISSUE = frozenset(
    {"document", "render_status", "render_error", "sent_at", "modified"}
)
