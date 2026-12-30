"""
Define swappable billing records and their tenant-scoped model rules.
"""

import json
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, models, transaction
from django.db.models import F, Q
from django.utils import timezone
from model_utils.models import SoftDeletableModel

from core.apps.billing import app_settings
from core.apps.billing.rendering.exceptions import (
    PERMANENT_RENDER_ERRORS,
    TRANSIENT_RENDER_ERRORS,
)
from core.apps.billing.rendering.filters import BILLING_JINJA_FILTERS
from core.apps.billing.rendering.generator import generate_pdf
from core.apps.scheduling.utils import queue_task
from core.apps.security.database import EncryptedCharField, EncryptedFieldModelMixin
from core.services.billing import (
    BillingDeliveryOptions,
    BillingDocumentResult,
    BillingHooks,
    BillingRecipient,
    get_billing_service,
)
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

LOGGER = logging.getLogger(__name__)
MAX_RENDER_ERROR_LENGTH = 500


def truncate_render_error(exc: Exception) -> str:
    """
    Return a short, bounded failure reason suitable for ``render_error``.
    """
    message = str(exc).strip() or type(exc).__name__
    return message[:MAX_RENDER_ERROR_LENGTH]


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


def default_billing_document_upload_to(
    instance: "AbstractBillingFinancialDocument",
    filename: str,
) -> str:
    """
    Build the default tenant-scoped PDF upload path without document numbers.
    """
    year = instance.issued_at.year if instance.issued_at else timezone.now().year
    return f"{connection.schema_name}/billing/{instance.DOC_TYPE}s/{year}/{instance.pk}.pdf"


def billing_document_upload_to(
    instance: "AbstractBillingFinancialDocument",
    filename: str,
) -> str:
    """
    Delegate PDF upload path resolution to ``DOCUMENT_UPLOAD_TO`` on the model class.
    """
    upload_to_fn = getattr(type(instance), "DOCUMENT_UPLOAD_TO")
    return upload_to_fn(instance, filename)


class AbstractBillingFinancialDocument(BaseModel):
    """
    Hold an issued document snapshot and its asynchronously rendered PDF.

    Invoice and Receipt share numbering, party references, payload, template,
    render state, and sent timestamp. Call `full_clean()` before writes to
    enforce type matching and issued-content immutability.
    """

    WRITABLE_AFTER_ISSUE = BILLING_DOCUMENT_WRITABLE_AFTER_ISSUE
    DOC_TYPE = None
    DOCUMENT_UPLOAD_TO = staticmethod(default_billing_document_upload_to)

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
    document = models.FileField(
        upload_to=billing_document_upload_to,
        null=True,
        blank=True,
    )
    render_status = models.CharField(
        max_length=10,
        choices=BillingRenderStatus.choices,
        default=BillingRenderStatus.PENDING,
    )
    render_error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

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

    @classmethod
    def load_for_render(cls, doc_id: str):
        """
        Fetch one document with its pinned template, or ``None`` if not found.
        """
        return cls.objects.select_related("template").filter(pk=doc_id).first()

    def should_skip_render(self) -> bool:
        """
        Return whether PDF rendering should be skipped for this document state.
        """
        return False

    def has_ready_file(self) -> bool:
        """
        Return ``True`` when the document is marked ready and its PDF exists in storage.
        """
        if self.render_status != BillingRenderStatus.READY:
            return False
        return bool(self.document.name) and self.document.storage.exists(
            self.document.name
        )

    def needs_render_requeue(self) -> bool:
        """
        Return ``True`` when this document failed rendering or lacks its stored PDF.
        """
        return (
            self.render_status == BillingRenderStatus.FAILED
            or not self.has_ready_file()
        )

    def mark_render_failed(
        self,
        reason: str,
        *,
        max_length: int = MAX_RENDER_ERROR_LENGTH,
    ) -> None:
        """
        Persist ``failed`` render state and a short reason without touching content fields.
        """
        self.render_status = BillingRenderStatus.FAILED
        self.render_error = reason[:max_length]
        self.save(update_fields=["render_status", "render_error", "modified"])

    def render_document(self) -> bool:
        """
        Render and store the PDF for this document inside the active schema.

        Marks permanent payload/template failures as ``failed`` and returns
        ``False``. Re-raises transient engine or storage errors for retry.
        """
        start = time.monotonic()
        schema_name = connection.schema_name
        if self.should_skip_render():
            LOGGER.info(
                "billing.render skipped doc_type=%s doc_id=%s schema=%s reason=not_issued",
                self.DOC_TYPE,
                self.pk,
                schema_name,
            )
            return False

        if self.has_ready_file():
            LOGGER.info(
                "billing.render skipped doc_type=%s doc_id=%s schema=%s reason=already_ready",
                self.DOC_TYPE,
                self.pk,
                schema_name,
            )
            return True

        try:
            pdf_bytes = generate_pdf(self.DOC_TYPE, self.payload, self.template)
            self.document.save(f"{self.pk}.pdf", ContentFile(pdf_bytes), save=False)
            self.render_status = BillingRenderStatus.READY
            self.render_error = ""
            self.save(
                update_fields=["document", "render_status", "render_error", "modified"]
            )
        except PERMANENT_RENDER_ERRORS as exc:
            self.mark_render_failed(truncate_render_error(exc))
            LOGGER.error(
                "billing.render failed_permanent doc_type=%s doc_id=%s schema=%s duration=%.3fs",
                self.DOC_TYPE,
                self.pk,
                schema_name,
                time.monotonic() - start,
            )
            return False

        LOGGER.info(
            "billing.render ready doc_type=%s doc_id=%s schema=%s duration=%.3fs",
            self.DOC_TYPE,
            self.pk,
            schema_name,
            time.monotonic() - start,
        )
        return True

    @classmethod
    def pending_render_queryset(cls, cutoff):
        """
        Return pending documents issued at or before ``cutoff`` for batch rendering.
        """
        return cls.objects.select_related("template").filter(
            render_status=BillingRenderStatus.PENDING,
            issued_at__lte=cutoff,
        )

    @classmethod
    def render_pending_documents(
        cls,
        batch_size: int = 50,
        min_age_seconds: int = 300,
    ) -> dict[str, int]:
        """
        Render up to ``batch_size`` old pending rows for this model without Celery.
        """
        cutoff = timezone.now() - timedelta(seconds=min_age_seconds)
        stats = {"total": 0, "ready": 0, "failed": 0}
        for doc in cls.pending_render_queryset(cutoff)[:batch_size]:
            stats["total"] += 1
            try:
                rendered = doc.render_document()
            except TRANSIENT_RENDER_ERRORS as exc:
                LOGGER.warning(
                    "billing.render pending_transient doc_type=%s doc_id=%s schema=%s error=%s",
                    doc.DOC_TYPE,
                    doc.pk,
                    connection.schema_name,
                    truncate_render_error(exc),
                )
                stats["failed"] += 1
                continue
            stats["ready" if rendered else "failed"] += 1
        return stats

    def enqueue_render_document(
        self,
        *,
        idempotency_key: str | None = None,
        send_email: bool | None = None,
    ) -> None:
        """
        Queue asynchronous PDF rendering for this document after transaction commit.
        """
        key = (
            idempotency_key
            if idempotency_key is not None
            else f"billing-render:{connection.schema_name}:{self.DOC_TYPE}:{self.pk}"
        )
        task_kwargs: dict[str, object] = {
            "doc_type": self.DOC_TYPE,
            "doc_id": str(self.pk),
            "on_commit": True,
            "idempotency_key": key,
        }
        if send_email is not None:
            task_kwargs["send_email"] = send_email
        queue_task(
            "core.apps.billing.tasks.render_document_pdf",
            **task_kwargs,
        )

    def enqueue_send_email(
        self,
        *,
        idempotency_key: str | None = None,
    ) -> None:
        """
        Queue asynchronous email delivery for this rendered document after commit.
        """
        key = (
            idempotency_key
            if idempotency_key is not None
            else f"billing-email:{connection.schema_name}:{self.DOC_TYPE}:{self.pk}"
        )
        queue_task(
            "core.apps.billing.tasks.send_document_email",
            doc_type=self.DOC_TYPE,
            doc_id=str(self.pk),
            on_commit=True,
            idempotency_key=key,
        )

    def build_service_result(self, *, created: bool = False):
        """
        Convert this document into a domain-agnostic ``BillingDocumentResult``.
        """
        total = getattr(self, "grand_total", None)
        if total is None:
            total = getattr(self, "amount_paid", "0")
        return BillingDocumentResult(
            doc_type=str(self.DOC_TYPE),
            doc_id=str(self.pk),
            number=self.number,
            created=created,
            render_status=self.render_status,
            currency=self.currency,
            total=str(total),
            already_sent=self.sent_at is not None,
            pdf_filename=f"{self.DOC_TYPE}-{self.number or self.pk}.pdf",
        )

    def read_stored_pdf_bytes(self) -> bytes | None:
        """
        Read stored PDF bytes from Django storage when the file exists.
        """
        if not self.document.name:
            return None
        with self.document.open("rb") as handle:
            return handle.read()

    def get_signed_pdf_url(self) -> str | None:
        """
        Return the storage URL for this document PDF when available.
        """
        if not self.document.name:
            return None
        try:
            return self.document.storage.url(self.document.name)
        except Exception:
            return None

    def deliver_document_email(self) -> bool:
        """
        Deliver this ready document to ``payload.recipient.email`` via ``BillingService``.

        Never alters ``render_status``. Sets ``sent_at`` only after at least one
        successful email dispatch.
        """
        if self.render_status != BillingRenderStatus.READY or not self.has_ready_file():
            LOGGER.info(
                "billing.email skipped doc_type=%s doc_id=%s schema=%s reason=not_ready",
                self.DOC_TYPE,
                self.pk,
                connection.schema_name,
            )
            return False

        if self.sent_at is not None:
            LOGGER.info(
                "billing.email skipped doc_type=%s doc_id=%s schema=%s reason=already_sent",
                self.DOC_TYPE,
                self.pk,
                connection.schema_name,
            )
            return True

        recipient_data = self.payload.get("recipient") or {}
        delivery = BillingDeliveryOptions(
            enabled=True,
            recipients=[
                BillingRecipient(
                    email=str(recipient_data.get("email") or ""),
                    role="recipient",
                    name=recipient_data.get("name"),
                )
            ],
            template_key=app_settings.EMAIL_TEMPLATE_KEY or None,
            locale=str(self.payload.get("locale") or ""),
        )
        hooks = BillingHooks(get_signed_url=lambda _res: self.get_signed_pdf_url())
        results = get_billing_service().deliver_existing(
            self.build_service_result(),
            delivery,
            pdf_bytes=self.read_stored_pdf_bytes(),
            hooks=hooks,
        )
        if any(r.success and not r.skipped for r in results):
            self.sent_at = timezone.now()
            self.save(update_fields=["sent_at", "modified"])
            return True
        return False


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

    def should_skip_render(self) -> bool:
        """
        Skip PDF rendering for invoices that are not yet in the ``issued`` status.
        """
        return self.status != BillingInvoiceStatus.ISSUED

    @classmethod
    def pending_render_queryset(cls, cutoff):
        """
        Restrict pending batch rendering to ``issued`` invoices.
        """
        return (
            super()
            .pending_render_queryset(cutoff)
            .filter(status=BillingInvoiceStatus.ISSUED)
        )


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
