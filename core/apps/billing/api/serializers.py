"""
DRF serializers for tenant-scoped billing REST APIs.

Provides model serializers for parties, tax IDs, tax rates, templates,
document series, invoices, and receipts, plus input and status serializers
with OpenAPI-friendly shapes for ``drf-spectacular``.
"""

from typing import TYPE_CHECKING

import pydantic
from rest_framework import serializers

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_invoice_template_model,
    get_party_model,
    get_party_tax_id_model,
    get_receipt_model,
    get_tax_rate_model,
)
from core.apps.billing.constants import BILLING_TAX_RATE_IMMUTABLE_FIELDS
from core.apps.billing.schemas import Address

if TYPE_CHECKING:
    from core.apps.billing.models_abstract import (
        AbstractBillingDocumentSeries,
        AbstractBillingInvoice,
        AbstractBillingInvoiceTemplate,
        AbstractBillingParty,
        AbstractBillingPartyTaxId,
        AbstractBillingReceipt,
        AbstractBillingTaxRate,
    )

Party: type["AbstractBillingParty"] = get_party_model()
PartyTaxId: type["AbstractBillingPartyTaxId"] = get_party_tax_id_model()
TaxRate: type["AbstractBillingTaxRate"] = get_tax_rate_model()
InvoiceTemplate: type["AbstractBillingInvoiceTemplate"] = get_invoice_template_model()
DocumentSeries: type["AbstractBillingDocumentSeries"] = get_document_series_model()
Invoice: type["AbstractBillingInvoice"] = get_invoice_model()
Receipt: type["AbstractBillingReceipt"] = get_receipt_model()

# Map model attname (e.g. "issuer_id") to serializer field name ("issuer").
TAX_RATE_IMMUTABLE_SERIALIZER_FIELDS: tuple[str, ...] = tuple(
    field.removesuffix("_id") for field in BILLING_TAX_RATE_IMMUTABLE_FIELDS
)


class PartyTaxIdSerializer(serializers.ModelSerializer):
    """
    Serialize encrypted tax identifiers attached to a billing party.

    Read-only fields: ``id``, ``party``, ``created``, ``modified``.
    """

    class Meta:
        model = PartyTaxId
        fields = ("id", "party", "scheme", "value", "created", "modified")
        read_only_fields = ("id", "party", "created", "modified")


class PartySerializer(serializers.ModelSerializer):
    """
    Serialize reusable issuer and recipient party profiles.

    Validation:
    - ``address`` must satisfy the ``Address`` schema (``line1``, ISO ``country``).

    Read-only fields: ``id``, ``tax_ids``, ``created``, ``modified``.
    """

    tax_ids = PartyTaxIdSerializer(many=True, read_only=True)

    class Meta:
        model = Party
        fields = (
            "id",
            "party_type",
            "name",
            "legal_name",
            "email",
            "phone",
            "address",
            "tax_ids",
            "created",
            "modified",
        )
        read_only_fields = ("id", "tax_ids", "created", "modified")

    def validate_address(self, value: dict[str, object]) -> dict[str, object]:
        """
        Ensure the saved party address matches the billing ``Address`` schema.
        """
        try:
            validated = Address.model_validate(value)
        except pydantic.ValidationError as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return validated.model_dump(mode="json")


class TaxRateSerializer(serializers.ModelSerializer):
    """
    Serialize dated flat-percentage tax rate brackets.

    Validation:
    - On PATCH, immutable fields (``issuer``, ``name``, ``tax_type``, ``rate``,
      ``country``, ``valid_from``) cannot be modified and return HTTP 400.
    - ``valid_to`` must not precede ``valid_from``.

    Read-only fields: ``id``, ``created``, ``modified``.
    """

    class Meta:
        model = TaxRate
        fields = (
            "id",
            "issuer",
            "name",
            "tax_type",
            "rate",
            "country",
            "valid_from",
            "valid_to",
            "is_active",
            "created",
            "modified",
        )
        read_only_fields = ("id", "created", "modified")

    def validate(self, attrs: dict[str, object]) -> dict[str, object]:
        """
        Reject changes to immutable fields on update and enforce date ordering.
        """
        if self.instance is not None:
            _reject_immutable_tax_rate_changes(self.instance, attrs)
            valid_from = attrs.get("valid_from", self.instance.valid_from)
            valid_to = attrs.get("valid_to", self.instance.valid_to)
        else:
            valid_from = attrs.get("valid_from")
            valid_to = attrs.get("valid_to")

        if valid_from is not None and valid_to is not None and valid_to < valid_from:  # type: ignore[operator]
            raise serializers.ValidationError(
                {"valid_to": "valid_to cannot be earlier than valid_from."}
            )
        return attrs


def _reject_immutable_tax_rate_changes(
    instance: "AbstractBillingTaxRate",
    attrs: dict[str, object],
) -> None:
    """
    Raise a field-scoped ``ValidationError`` if an immutable tax rate field changes.
    """
    errors: dict[str, str] = {}
    for field in TAX_RATE_IMMUTABLE_SERIALIZER_FIELDS:
        if field in attrs and attrs[field] != getattr(instance, field):
            errors[field] = (
                "This field is immutable. End-date this rate and create a new one."
            )
    if errors:
        raise serializers.ValidationError(errors)


class InvoiceTemplateSerializer(serializers.ModelSerializer):
    """
    Serialize semantic-versioned billing HTML templates.

    Read-only fields: ``id``, ``created``, ``modified``.
    """

    class Meta:
        model = InvoiceTemplate
        fields = (
            "id",
            "name",
            "interface_type",
            "version",
            "template",
            "is_active",
            "created",
            "modified",
        )
        read_only_fields = ("id", "created", "modified")


class DocumentSeriesSerializer(serializers.ModelSerializer):
    """
    Serialize sequential numbering series for invoices and receipts.

    Read-only fields: ``id``, ``created``, ``modified``.
    """

    class Meta:
        model = DocumentSeries
        fields = (
            "id",
            "doc_type",
            "issuer",
            "prefix",
            "suffix",
            "next_value",
            "created",
            "modified",
        )
        read_only_fields = ("id", "created", "modified")


class InvoiceListSerializer(serializers.ModelSerializer):
    """
    Serialize invoice summary fields for list responses.
    """

    class Meta:
        model = Invoice
        fields = (
            "id",
            "series",
            "number",
            "issued_at",
            "issuer",
            "recipient",
            "currency",
            "template",
            "status",
            "due_date",
            "grand_total",
            "render_status",
            "render_error",
            "sent_at",
            "created",
            "modified",
        )
        read_only_fields = fields


class InvoiceDetailSerializer(InvoiceListSerializer):
    """
    Serialize full invoice details including the frozen JSON ``payload``.
    """

    class Meta(InvoiceListSerializer.Meta):
        fields = (*InvoiceListSerializer.Meta.fields, "payload")
        read_only_fields = fields


class InvoiceLineInputSerializer(serializers.Serializer):
    """
    Validate a single billable line item submitted when issuing a document.
    """

    description = serializers.CharField(min_length=1)
    hsn_code = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    quantity = serializers.DecimalField(max_digits=20, decimal_places=4)
    unit_price = serializers.DecimalField(max_digits=20, decimal_places=4)
    tax_rate_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )


class InvoiceCreateSerializer(serializers.Serializer):
    """
    Validate request payloads for issuing an invoice.

    ``issuer`` and ``recipient`` accept either ``{"party_id": "<uuid>"}`` or
    an inline ``PartySnapshot`` JSON object.
    """

    id = serializers.UUIDField(required=False)
    series = serializers.UUIDField()
    template = serializers.UUIDField()
    issuer = serializers.JSONField()
    recipient = serializers.JSONField()
    shipping_address = serializers.JSONField(required=False, allow_null=True)
    currency = serializers.CharField(min_length=3, max_length=3)
    due_date = serializers.DateField(required=False, allow_null=True)
    issued_at = serializers.DateTimeField(required=False, allow_null=True)
    lines = InvoiceLineInputSerializer(many=True, allow_empty=False)
    locale = serializers.CharField(required=False, default="en-IN", min_length=2)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class ReceiptListSerializer(serializers.ModelSerializer):
    """
    Serialize receipt summary fields for list responses.
    """

    class Meta:
        model = Receipt
        fields = (
            "id",
            "series",
            "number",
            "issued_at",
            "issuer",
            "recipient",
            "currency",
            "template",
            "invoice",
            "amount_paid",
            "payment_ref",
            "payment_method",
            "paid_at",
            "render_status",
            "render_error",
            "sent_at",
            "created",
            "modified",
        )
        read_only_fields = fields


class ReceiptDetailSerializer(ReceiptListSerializer):
    """
    Serialize full receipt details including the frozen JSON ``payload``.
    """

    class Meta(ReceiptListSerializer.Meta):
        fields = (*ReceiptListSerializer.Meta.fields, "payload")
        read_only_fields = fields


class ReceiptCreateSerializer(serializers.Serializer):
    """
    Validate request payloads for issuing a receipt.

    When ``invoice`` is supplied, party snapshots, currency, and invoice
    reference are auto-populated from the linked invoice and ``lines`` must
    be empty or omitted.
    """

    id = serializers.UUIDField(required=False)
    series = serializers.UUIDField()
    template = serializers.UUIDField()
    invoice = serializers.UUIDField(required=False, allow_null=True)
    issuer = serializers.JSONField(required=False, allow_null=True)
    recipient = serializers.JSONField(required=False, allow_null=True)
    currency = serializers.CharField(
        required=False, allow_null=True, min_length=3, max_length=3
    )
    amount_paid = serializers.DecimalField(max_digits=20, decimal_places=4)
    payment_ref = serializers.CharField(min_length=1, max_length=255)
    payment_method = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, max_length=50
    )
    paid_at = serializers.DateTimeField()
    issued_at = serializers.DateTimeField(required=False, allow_null=True)
    lines = InvoiceLineInputSerializer(many=True, required=False, default=list)
    locale = serializers.CharField(required=False, default="en-IN", min_length=2)
    notes = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class BillingStatusResponseSerializer(serializers.Serializer):
    """
    Describe status responses returned by PDF download and rerender actions.
    """

    detail = serializers.CharField()
    render_status = serializers.CharField(required=False)
    code = serializers.CharField(required=False)
