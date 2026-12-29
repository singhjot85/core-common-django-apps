"""
Define swappable billing records and their tenant-scoped model rules.
"""

import json

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models, transaction
from django.db.models import F, Q
from model_utils.models import SoftDeletableModel

from core.apps.billing.rendering.filters import BILLING_JINJA_FILTERS
from core.apps.security.database import EncryptedCharField, EncryptedFieldModelMixin
from core.utils.models import BaseModel, BaseTemplateModel

from .constants import (
    BILLING_DOCUMENT_WRITABLE_AFTER_ISSUE,
    BILLING_TAX_RATE_IMMUTABLE_FIELDS,
    BillingDocumentType,
    BillingInvoiceStatus,
    BillingPartyType,
    BillingRenderStatus,
    BillingTaxIdScheme,
    BillingTemplateInterfaceType,
)


class AbstractBillingParty(BaseModel):
    """
    Store a reusable issuer or recipient profile in one tenant schema.

    A party is mutable and serves UI suggestions. Issued documents keep their
    own full party snapshots in the payload.
    """

    party_type = models.CharField(
        max_length=10, choices=BillingPartyType.choices, null=True, blank=True
    )
    name = models.CharField(max_length=255)
    legal_name = models.CharField(max_length=255, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    address = models.JSONField(
        default=dict,
        encoder=DjangoJSONEncoder,
        decoder=json.JSONDecoder,
    )

    class Meta:
        abstract = True

    def __str__(self) -> str:
        """
        Return the party's display name.
        """
        return self.name


class AbstractBillingPartyTaxId(EncryptedFieldModelMixin, BaseModel):
    """
    Store one tax identity for each scheme on a saved party.

    A database constraint prevents duplicate schemes for the same party.
    """

    party = models.ForeignKey(
        settings.BILLING_PARTY_MODEL, on_delete=models.CASCADE, related_name="tax_ids"
    )
    scheme = models.CharField(max_length=20, choices=BillingTaxIdScheme.choices)
    value = EncryptedCharField()

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["party", "scheme"], name="billing_party_tax_scheme_uniq"
            )
        ]


class AbstractBillingTaxRate(BaseModel):
    """
    Store a dated percentage bracket for one issuer or as a global default.

    The tax regime chooses which rates apply. Existing bracket identity and
    percentage cannot change; end-date the row and create a new one.
    """

    IMMUTABLE_FIELDS = BILLING_TAX_RATE_IMMUTABLE_FIELDS

    issuer = models.ForeignKey(
        settings.BILLING_PARTY_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="tax_rates",
    )
    name = models.CharField(max_length=100)
    tax_type = models.CharField(max_length=20)
    rate = models.DecimalField(max_digits=7, decimal_places=4)
    country = models.CharField(max_length=2)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=Q(rate__gte=0), name="billing_tax_rate_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                name="billing_tax_rate_valid_dates",
            ),
        ]

    def save(self, *args, **kwargs):
        """
        Keep a bracket's identity and percentage fixed after creation.
        """
        if not self._state.adding:
            previous = type(self).objects.get(pk=self.pk)

            if any(
                getattr(self, field) != getattr(previous, field)
                for field in self.IMMUTABLE_FIELDS
            ):
                raise ValidationError("Create a new tax rate and end-date the old one.")

        return super().save(*args, **kwargs)


class AbstractBillingInvoiceTemplate(BaseTemplateModel, SoftDeletableModel):
    """
    Store a semantic-versioned HTML template (with inline CSS) for billing docs.

    Inherits schema-scoped caching and the tenant-bound Jinja2 sandbox from
    ``BaseTemplateModel``. Source fields become immutable once an invoice or
    receipt references the row; create a new version for edits.
    """

    INTERFACE_TYPE_CHOICES = BillingTemplateInterfaceType.choices
    TEMPLATE_FIELDS = {
        "template": "html",
    }
    CACHABLE_FIELDS = tuple(TEMPLATE_FIELDS)

    name = models.CharField(max_length=100, default="default")
    interface_type = models.CharField(
        max_length=255,
        choices=BillingTemplateInterfaceType.choices,
    )

    class Meta(BaseTemplateModel.Meta):
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["interface_type", "name", "version"],
                name="billing_template_version_uniq",
            )
        ]

    @classmethod
    def additional_jinja_filters(cls) -> dict[str, object]:
        """
        Register Babel-based formatting filters on this model's Jinja sandbox.
        """
        return BILLING_JINJA_FILTERS

    def clean(self) -> None:
        """
        Reject source edits when an issued document uses this template version.
        """
        super().clean()
        if self._state.adding:
            return

        previous = type(self).objects.get(pk=self.pk)
        if self.template != previous.template and (
            self.invoices.exists() or self.receipts.exists()
        ):
            raise ValidationError("A used template cannot change its HTML source.")


class AbstractBillingDocumentSeries(BaseModel):
    """
    Allocate consecutive numbers for one document type and optional issuer.

    Allocation locks this row in a transaction so concurrent issuance cannot
    reuse a sequence value.
    """

    doc_type = models.CharField(max_length=10, choices=BillingDocumentType.choices)
    issuer = models.ForeignKey(
        settings.BILLING_PARTY_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="document_series",
    )
    prefix = models.CharField(max_length=20, blank=True)
    suffix = models.CharField(max_length=20, blank=True)
    next_value = models.PositiveIntegerField(default=1)

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=Q(next_value__gte=1), name="billing_series_next_positive"
            )
        ]

    def allocate_number(self) -> str:
        """
        Lock and increment this series, returning its next document number.
        """
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            number = f"{locked.prefix}{locked.next_value}{locked.suffix}"
            if len(number) > 32:
                raise ValidationError("Document number exceeds 32 characters.")
            locked.next_value += 1
            locked.save(update_fields=["next_value", "modified"])
            self.next_value = locked.next_value
            return number


class AbstractBillingFinancialDocument(BaseModel):
    """
    Hold an issued document snapshot and its asynchronously rendered PDF.

    Invoice and Receipt share numbering, party references, payload, template,
    render state, and sent timestamp. Call `full_clean()` before writes to
    enforce type matching and issued-content immutability.
    """

    series = models.ForeignKey(
        settings.BILLING_DOCUMENT_SERIES_MODEL, on_delete=models.PROTECT
    )
    number = models.CharField(max_length=32, null=True, blank=True)
    issued_at = models.DateTimeField(null=True, blank=True)
    issuer = models.ForeignKey(
        settings.BILLING_PARTY_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_%(class)ss",
    )
    recipient = models.ForeignKey(
        settings.BILLING_PARTY_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="received_%(class)ss",
    )
    currency = models.CharField(max_length=3)
    payload = models.JSONField(
        default=dict,
        encoder=DjangoJSONEncoder,
        decoder=json.JSONDecoder,
    )
    template = models.ForeignKey(
        settings.BILLING_INVOICE_TEMPLATE_MODEL,
        on_delete=models.PROTECT,
        related_name="%(class)ss",
    )
    document = models.FileField(upload_to="billing/documents/", null=True, blank=True)
    render_status = models.CharField(
        max_length=10,
        choices=BillingRenderStatus.choices,
        default=BillingRenderStatus.PENDING,
    )
    render_error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    WRITABLE_AFTER_ISSUE = BILLING_DOCUMENT_WRITABLE_AFTER_ISSUE
    DOC_TYPE = None

    class Meta:
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["series", "number"],
                name="%(app_label)s_%(class)s_series_number_uniq",
            )
        ]

    def clean(self):
        """
        Validate type matching and protect every issued financial field.

        Only PDF render fields and sent time may change after issuance.
        Django does not call `clean()` automatically from `save()`.
        """
        super().clean()

        if self.series.doc_type != self.DOC_TYPE:
            raise ValidationError("The document and series types must match.")

        if self.template.interface_type != self.DOC_TYPE:
            raise ValidationError("The document and template types must match.")

        if not self._state.adding:
            previous = type(self).objects.get(pk=self.pk)
            if previous.issued_at is not None and any(
                getattr(self, field.attname) != getattr(previous, field.attname)
                for field in self._meta.concrete_fields
                if field.attname not in self.WRITABLE_AFTER_ISSUE
            ):
                raise ValidationError("Issued document content is immutable.")

    def save(self, *args, **kwargs):
        """
        Assign a locked number when an issue timestamp is first persisted.

        The caller must run `full_clean()` before this write. If the caller
        uses `update_fields`, include the new number in the same write.
        """
        update_fields = kwargs.get("update_fields")
        with transaction.atomic():
            if self.issued_at is not None and self.number is None:
                self.number = self.series.allocate_number()
                if update_fields is not None:
                    kwargs["update_fields"] = set(update_fields) | {"number"}
            return super().save(*args, **kwargs)


class AbstractBillingInvoice(AbstractBillingFinancialDocument):
    """
    Store an invoice issue snapshot and a reportable total.

    Receipt rows, rather than a paid flag, determine payment state.
    """

    DOC_TYPE = BillingDocumentType.INVOICE
    status = models.CharField(
        max_length=10,
        choices=BillingInvoiceStatus.choices,
        default=BillingInvoiceStatus.ISSUED,
    )
    due_date = models.DateField(null=True, blank=True)
    grand_total = models.DecimalField(max_digits=20, decimal_places=4)

    class Meta(AbstractBillingFinancialDocument.Meta):
        abstract = True
        indexes = [models.Index(fields=["status", "issued_at"])]
        permissions = [("can_download_document", "Can download documents")]


class AbstractBillingReceipt(AbstractBillingFinancialDocument):
    """
    Store payment evidence, optionally linked to an issued invoice.

    A unique gateway reference prevents duplicate receipt records for one
    transaction.
    """

    DOC_TYPE = BillingDocumentType.RECEIPT
    invoice = models.ForeignKey(
        settings.BILLING_INVOICE_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="receipts",
    )
    amount_paid = models.DecimalField(max_digits=20, decimal_places=4)
    payment_ref = models.CharField(max_length=255, unique=True)
    payment_method = models.CharField(max_length=50, blank=True)
    paid_at = models.DateTimeField()

    class Meta(AbstractBillingFinancialDocument.Meta):
        abstract = True
        indexes = [models.Index(fields=["invoice"])]
