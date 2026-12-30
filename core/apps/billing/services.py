"""
ORM-coupled issuance service for billing invoices and receipts.

While ``core.services.billing`` is domain-agnostic (zero Django model imports),
this module binds party resolution, flat-percentage tax calculation, series
numbering, overpayment checks, and deterministic idempotency to the swappable
billing models.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING
from uuid import UUID, uuid5

import pydantic
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_invoice_template_model,
    get_party_model,
    get_receipt_model,
    get_tax_rate_model,
)
from core.apps.billing.constants import (
    BillingDocumentType,
    BillingInvoiceStatus,
    BillingTemplateInterfaceType,
)
from core.apps.billing.schemas import (
    InvoicePayload,
    InvoiceRef,
    Line,
    PartySnapshot,
    PaymentInfo,
    ReceiptPayload,
    TaxLine,
    Totals,
)

if TYPE_CHECKING:
    from core.apps.billing.models_abstract import (
        AbstractBillingDocumentSeries,
        AbstractBillingInvoice,
        AbstractBillingInvoiceTemplate,
        AbstractBillingParty,
        AbstractBillingReceipt,
        AbstractBillingTaxRate,
    )

Party: type["AbstractBillingParty"] = get_party_model()
TaxRate: type["AbstractBillingTaxRate"] = get_tax_rate_model()
InvoiceTemplate: type["AbstractBillingInvoiceTemplate"] = get_invoice_template_model()
DocumentSeries: type["AbstractBillingDocumentSeries"] = get_document_series_model()
Invoice: type["AbstractBillingInvoice"] = get_invoice_model()
Receipt: type["AbstractBillingReceipt"] = get_receipt_model()

MONEY_QUANTIZER = Decimal("0.01")
HUNDRED = Decimal("100")
BILLING_RECEIPT_NAMESPACE = UUID("6f3c8e7a-2b4d-4c8e-9a1b-5d7e8f9a0b1c")


class BillingServiceError(Exception):
    """
    Base exception for domain errors raised by billing issuance operations.
    """

    def __init__(self, detail: str | dict[str, object]) -> None:
        """
        Store a structured error detail message or mapping.
        """
        super().__init__(str(detail))
        self.detail = detail


class BillingValidationError(BillingServiceError):
    """
    Raised when billing input violates business or schema rules (HTTP 400).
    """


class BillingNotFoundError(BillingServiceError):
    """
    Raised when a referenced billing record does not exist (HTTP 404).
    """


class BillingConflictError(BillingServiceError):
    """
    Raised on idempotency mismatches or conflicting payment references (HTTP 409).
    """


@dataclass(frozen=True)
class _InvoiceIssueContext:
    """
    Prepared, validated state for issuing one invoice atomically.
    """

    client_id: UUID | None
    series: "AbstractBillingDocumentSeries"
    template: "AbstractBillingInvoiceTemplate"
    issuer_party: "AbstractBillingParty | None"
    recipient_party: "AbstractBillingParty | None"
    currency: str
    due_date: date | None
    issued_at: datetime
    grand_total: Decimal
    base_payload: dict[str, object]
    canonical_payload: dict[str, object]


@dataclass(frozen=True)
class _ReceiptIssueContext:
    """
    Prepared, validated state for issuing one receipt atomically.
    """

    client_id: UUID
    series: "AbstractBillingDocumentSeries"
    template: "AbstractBillingInvoiceTemplate"
    invoice: "AbstractBillingInvoice | None"
    issuer_party: "AbstractBillingParty | None"
    recipient_party: "AbstractBillingParty | None"
    currency: str
    amount_paid: Decimal
    payment_ref: str
    payment_method: str
    paid_at: datetime
    issued_at: datetime
    base_payload: dict[str, object]
    canonical_payload: dict[str, object]


class BillingIssuanceService:
    """
    Cohesive domain service for issuing immutable invoices and receipts.
    """

    @staticmethod
    def receipt_id_for_payment_ref(payment_ref: str) -> UUID:
        """
        Derive a deterministic receipt UUID from a unique gateway payment reference.
        """
        return uuid5(BILLING_RECEIPT_NAMESPACE, f"receipt:{payment_ref}")

    def issue_invoice(
        self,
        data: Mapping[str, object],
    ) -> tuple["AbstractBillingInvoice", bool]:
        """
        Atomically issue an invoice with client-supplied ``id`` idempotency.
        """
        ctx = self._prepare_invoice_context(data)
        try:
            with transaction.atomic():
                existing = self._check_existing_invoice(ctx)
                if existing is not None:
                    return existing, False
                return self._persist_new_invoice(ctx), True
        except IntegrityError as exc:
            existing = self._check_existing_invoice(ctx)
            if existing is not None:
                return existing, False
            raise BillingConflictError(
                "Could not issue invoice due to a conflict."
            ) from exc

    def issue_receipt(
        self,
        data: Mapping[str, object] | PaymentInfo,
    ) -> tuple["AbstractBillingReceipt", bool]:
        """
        Atomically issue a receipt with deterministic ``payment_ref`` idempotency.
        """
        normalized = (
            data.to_service_payload() if isinstance(data, PaymentInfo) else data
        )
        ctx = self._prepare_receipt_context(normalized)
        try:
            with transaction.atomic():
                existing = self._check_existing_receipt(ctx)
                if existing is not None:
                    return existing, False
                if ctx.invoice is not None:
                    self._check_invoice_payment_bounds(
                        ctx.invoice,
                        ctx.amount_paid,
                        ctx.currency,
                        ctx.client_id,
                    )
                return self._persist_new_receipt(ctx), True
        except IntegrityError as exc:
            existing = self._check_existing_receipt(ctx)
            if existing is not None:
                return existing, False
            raise BillingConflictError(
                f"Receipt with payment_ref '{ctx.payment_ref}' already exists."
            ) from exc

    def resolve_party_snapshot(
        self,
        spec: Mapping[str, object],
    ) -> tuple[dict[str, object], "AbstractBillingParty | None"]:
        """
        Resolve ``{"party_id": "<uuid>"}`` or an inline snapshot to a frozen dict.
        """
        if not isinstance(spec, Mapping):
            raise BillingValidationError("Party specification must be an object.")
        if "party_id" in spec:
            return self._resolve_party_by_id(spec["party_id"])
        try:
            snapshot = PartySnapshot.model_validate(spec)
        except pydantic.ValidationError as exc:
            raise BillingValidationError(self._format_pydantic_error(exc)) from exc
        return snapshot.model_dump(mode="json"), None

    def calculate_invoice_lines_and_totals(
        self,
        lines: Sequence[Mapping[str, object]],
        issuer_id: UUID | None,
        effective_date: date,
    ) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
        """
        Compute validated invoice lines, aggregated tax lines, and totals.
        """
        if not lines:
            raise BillingValidationError("At least one line item is required.")

        computed_lines: list[dict[str, object]] = []
        tax_buckets: dict[tuple[str, str, Decimal], list[Decimal]] = {}
        subtotal = Decimal("0.00")
        tax_total = Decimal("0.00")

        for raw_line in lines:
            quantity = self._to_decimal(raw_line["quantity"], "quantity")
            unit_price = self._to_decimal(raw_line["unit_price"], "unit_price")
            taxable_amount = self._quantize_money(quantity * unit_price)
            rates = self._load_valid_tax_rates(
                raw_line.get("tax_rate_ids") or (), issuer_id, effective_date
            )
            line_taxes = self._compute_line_taxes(taxable_amount, rates)
            subtotal += taxable_amount
            tax_total += self._accumulate_tax_buckets(line_taxes, tax_buckets)
            computed_lines.append(
                self._build_line_dict(raw_line, quantity, unit_price, line_taxes)
            )

        return (
            computed_lines,
            self._build_summary_taxes(tax_buckets),
            self._build_totals_dict(subtotal, tax_total),
        )

    @staticmethod
    def _quantize_money(value: Decimal) -> Decimal:
        """
        Round a decimal monetary amount to two decimal places using ROUND_HALF_UP.
        """
        return value.quantize(MONEY_QUANTIZER, rounding=ROUND_HALF_UP)

    @staticmethod
    def _to_decimal(value: object, field_name: str) -> Decimal:
        """
        Parse a non-float numeric value into ``Decimal`` or raise a validation error.
        """
        if isinstance(value, bool) or isinstance(value, float):
            raise BillingValidationError(
                f"Field '{field_name}' must be a string, int, or Decimal, not {type(value).__name__}."
            )
        try:
            return Decimal(str(value))
        except InvalidOperation as exc:
            raise BillingValidationError(
                f"Field '{field_name}' is not a valid decimal: {value!r}."
            ) from exc

    @staticmethod
    def _parse_uuid(value: object, field_name: str) -> UUID:
        """
        Parse a UUID value or raise ``BillingValidationError``.
        """
        if isinstance(value, UUID):
            return value
        try:
            return UUID(str(value))
        except (ValueError, TypeError) as exc:
            raise BillingValidationError(
                f"Field '{field_name}' must be a valid UUID."
            ) from exc

    @staticmethod
    def _format_pydantic_error(exc: pydantic.ValidationError) -> str:
        """
        Format a Pydantic validation error into a single concise message.
        """
        messages = [
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
            for err in exc.errors()
        ]
        return "; ".join(messages) or "Invalid billing payload."

    def _resolve_party_by_id(
        self,
        raw_party_id: object,
    ) -> tuple[dict[str, object], "AbstractBillingParty"]:
        """
        Load an active party and its tax IDs into a frozen snapshot dictionary.
        """
        party_id = self._parse_uuid(raw_party_id, "party_id")
        party = (
            Party.available_objects.prefetch_related("tax_ids")
            .filter(pk=party_id)
            .first()
        )
        if party is None:
            raise BillingNotFoundError(f"Party '{party_id}' not found.")

        tax_ids = [
            {"scheme": item.scheme, "value": item.value}
            for item in party.tax_ids.filter(is_removed=False).order_by("scheme")
        ]
        payload: dict[str, object] = {
            "ref": str(party.pk),
            "name": party.name,
            "legal_name": party.legal_name or None,
            "tax_ids": tax_ids,
            "address": party.address,
            "email": party.email or None,
            "phone": party.phone or None,
        }
        try:
            snapshot = PartySnapshot.model_validate(payload)
        except pydantic.ValidationError as exc:
            raise BillingValidationError(self._format_pydantic_error(exc)) from exc
        return snapshot.model_dump(mode="json"), party

    def _load_valid_tax_rates(
        self,
        tax_rate_ids: Sequence[object],
        issuer_id: UUID | None,
        effective_date: date,
    ) -> list["AbstractBillingTaxRate"]:
        """
        Fetch and validate tax rates are active, effective, and usable by the issuer.
        """
        if not tax_rate_ids:
            return []

        parsed_ids = [
            self._parse_uuid(rate_id, "tax_rate_ids") for rate_id in tax_rate_ids
        ]
        rate_map = {
            rate.pk: rate
            for rate in TaxRate.available_objects.filter(pk__in=parsed_ids)
        }
        rates: list["AbstractBillingTaxRate"] = []
        for rate_id in parsed_ids:
            rate = rate_map.get(rate_id)
            if rate is None:
                raise BillingNotFoundError(f"Tax rate '{rate_id}' not found.")
            self._validate_tax_rate_eligibility(rate, issuer_id, effective_date)
            rates.append(rate)
        return rates

    @staticmethod
    def _validate_tax_rate_eligibility(
        rate: "AbstractBillingTaxRate",
        issuer_id: UUID | None,
        effective_date: date,
    ) -> None:
        """
        Verify a tax rate is active, within its date window, and owned or global.
        """
        if not rate.is_active:
            raise BillingValidationError(f"Tax rate '{rate.name}' is not active.")
        if rate.valid_from > effective_date or (
            rate.valid_to is not None and rate.valid_to < effective_date
        ):
            raise BillingValidationError(
                f"Tax rate '{rate.name}' is not effective on {effective_date.isoformat()}."
            )
        if rate.issuer_id is not None and rate.issuer_id != issuer_id:
            raise BillingValidationError(
                f"Tax rate '{rate.name}' does not belong to the selected issuer."
            )

    def _compute_line_taxes(
        self,
        taxable_amount: Decimal,
        rates: Sequence["AbstractBillingTaxRate"],
    ) -> list[dict[str, object]]:
        """
        Calculate flat-percentage ``TaxLine`` dicts for one line item.
        """
        return [
            TaxLine(
                name=rate.name,
                tax_type=rate.tax_type,
                rate=rate.rate,
                taxable_amount=taxable_amount,
                amount=self._quantize_money(taxable_amount * rate.rate / HUNDRED),
            ).model_dump(mode="json")
            for rate in rates
        ]

    @staticmethod
    def _accumulate_tax_buckets(
        line_taxes: Sequence[Mapping[str, object]],
        tax_buckets: dict[tuple[str, str, Decimal], list[Decimal]],
    ) -> Decimal:
        """
        Add a line's taxes into document-level buckets and return the line tax total.
        """
        total = Decimal("0.00")
        for tax in line_taxes:
            key = (str(tax["name"]), str(tax["tax_type"]), Decimal(str(tax["rate"])))
            bucket = tax_buckets.setdefault(key, [Decimal("0.00"), Decimal("0.00")])
            bucket[0] += Decimal(str(tax["taxable_amount"]))
            amount = Decimal(str(tax["amount"]))
            bucket[1] += amount
            total += amount
        return total

    def _build_line_dict(
        self,
        raw_line: Mapping[str, object],
        quantity: Decimal,
        unit_price: Decimal,
        line_taxes: list[dict[str, object]],
    ) -> dict[str, object]:
        """
        Validate and serialize a single computed invoice line.
        """
        try:
            line = Line.model_validate(
                {
                    "description": raw_line["description"],
                    "hsn_code": raw_line.get("hsn_code") or None,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "taxes": line_taxes,
                }
            )
        except pydantic.ValidationError as exc:
            raise BillingValidationError(self._format_pydantic_error(exc)) from exc
        return line.model_dump(mode="json")

    def _build_summary_taxes(
        self,
        tax_buckets: Mapping[tuple[str, str, Decimal], list[Decimal]],
    ) -> list[dict[str, object]]:
        """
        Build deterministic document-level aggregated ``TaxLine`` dictionaries.
        """
        return [
            TaxLine(
                name=name,
                tax_type=tax_type,
                rate=rate,
                taxable_amount=self._quantize_money(amounts[0]),
                amount=self._quantize_money(amounts[1]),
            ).model_dump(mode="json")
            for (name, tax_type, rate), amounts in sorted(tax_buckets.items())
        ]

    def _build_totals_dict(
        self, subtotal: Decimal, tax_total: Decimal
    ) -> dict[str, object]:
        """
        Build quantized document totals with ``round_off`` set to zero.
        """
        rounded_subtotal = self._quantize_money(subtotal)
        rounded_tax = self._quantize_money(tax_total)
        round_off = Decimal("0.00")
        grand_total = self._quantize_money(rounded_subtotal + rounded_tax + round_off)
        return Totals(
            subtotal=rounded_subtotal,
            tax_total=rounded_tax,
            round_off=round_off,
            grand_total=grand_total,
        ).model_dump(mode="json")

    def _canonicalize_value(self, value: object) -> object:
        """
        Convert values into a deterministic JSON-comparable structure.
        """
        result: object = value
        if isinstance(value, Decimal):
            text = format(value, "f")
            result = (text.rstrip("0").rstrip(".") if "." in text else text) or "0"
        elif isinstance(value, (datetime, date)):
            result = value.isoformat()
        elif isinstance(value, UUID):
            result = str(value)
        elif isinstance(value, Mapping):
            result = {
                str(k): self._canonicalize_value(v) for k, v in sorted(value.items())
            }
        elif isinstance(value, (list, tuple)):
            result = [self._canonicalize_value(item) for item in value]
        return result

    def _normalize_payload_for_compare(
        self, payload: Mapping[str, object]
    ) -> dict[str, object]:
        """
        Strip server-assigned volatile keys before comparing idempotent payloads.
        """
        ignored = {"number", "issued_at"}
        return {
            str(key): self._canonicalize_value(value)
            for key, value in sorted(payload.items())
            if key not in ignored
        }

    def _resolve_series(
        self,
        raw_series_id: object,
        expected_doc_type: str,
    ) -> "AbstractBillingDocumentSeries":
        """
        Fetch an active document series and confirm its ``doc_type`` matches.
        """
        series_id = self._parse_uuid(raw_series_id, "series")
        series = DocumentSeries.available_objects.filter(pk=series_id).first()
        if series is None:
            raise BillingNotFoundError(f"Document series '{series_id}' not found.")
        if series.doc_type != expected_doc_type:
            raise BillingValidationError(
                f"Series '{series_id}' has doc_type '{series.doc_type}', expected '{expected_doc_type}'."
            )
        return series

    def _resolve_template(
        self,
        raw_template_id: object,
        expected_interface_type: str,
    ) -> "AbstractBillingInvoiceTemplate":
        """
        Fetch an active template and confirm its ``interface_type`` matches.
        """
        template_id = self._parse_uuid(raw_template_id, "template")
        template = InvoiceTemplate.available_objects.filter(pk=template_id).first()
        if template is None:
            raise BillingNotFoundError(f"Template '{template_id}' not found.")
        if template.interface_type != expected_interface_type:
            raise BillingValidationError(
                f"Template '{template_id}' has interface_type '{template.interface_type}', "
                f"expected '{expected_interface_type}'."
            )
        return template

    def _validate_invoice_payload(
        self, raw_payload: Mapping[str, object]
    ) -> dict[str, object]:
        """
        Validate an invoice payload dict with ``InvoicePayload``.
        """
        try:
            validated = InvoicePayload.model_validate(raw_payload)
        except pydantic.ValidationError as exc:
            raise BillingValidationError(self._format_pydantic_error(exc)) from exc
        return validated.model_dump(mode="json")

    def _prepare_invoice_context(
        self, data: Mapping[str, object]
    ) -> _InvoiceIssueContext:
        """
        Resolve all references, totals, and canonical payloads for an invoice request.
        """
        client_id = self._parse_uuid(data["id"], "id") if data.get("id") else None
        series = self._resolve_series(data["series"], BillingDocumentType.INVOICE)
        template = self._resolve_template(
            data["template"], BillingTemplateInterfaceType.INVOICE
        )
        issuer_snap, issuer_party = self.resolve_party_snapshot(data["issuer"])  # type: ignore[arg-type]
        recipient_snap, recipient_party = self.resolve_party_snapshot(data["recipient"])  # type: ignore[arg-type]
        issued_at: datetime = data.get("issued_at") or timezone.now()  # type: ignore[assignment]
        lines, taxes, totals = self.calculate_invoice_lines_and_totals(
            data["lines"],  # type: ignore[arg-type]
            issuer_party.pk if issuer_party else None,
            issued_at.date(),
        )
        raw_payload: dict[str, object] = {
            "schema_version": 1,
            "number": None,
            "issued_at": issued_at,
            "issuer": issuer_snap,
            "recipient": recipient_snap,
            "shipping_address": data.get("shipping_address") or None,
            "currency": data["currency"],
            "due_date": data.get("due_date") or None,
            "lines": lines,
            "taxes": taxes,
            "totals": totals,
            "locale": data.get("locale") or "en-IN",
            "notes": data.get("notes") or None,
        }
        base_payload = self._validate_invoice_payload(raw_payload)
        return _InvoiceIssueContext(
            client_id=client_id,
            series=series,
            template=template,
            issuer_party=issuer_party,
            recipient_party=recipient_party,
            currency=str(data["currency"]),
            due_date=data.get("due_date") or None,  # type: ignore[arg-type]
            issued_at=issued_at,
            grand_total=Decimal(str(totals["grand_total"])),
            base_payload=base_payload,
            canonical_payload=self._normalize_payload_for_compare(base_payload),
        )

    def _check_existing_invoice(
        self, ctx: _InvoiceIssueContext
    ) -> "AbstractBillingInvoice | None":
        """
        Return an existing invoice for matching idempotent retries, or raise 409.
        """
        if ctx.client_id is None:
            return None
        existing = Invoice.objects.select_for_update().filter(pk=ctx.client_id).first()
        if existing is None:
            return None
        matches = (
            existing.series_id == ctx.series.pk
            and existing.template_id == ctx.template.pk
            and self._normalize_payload_for_compare(existing.payload)
            == ctx.canonical_payload
        )
        if not matches:
            raise BillingConflictError(
                f"Invoice '{ctx.client_id}' already exists with a different payload."
            )
        return existing

    def _persist_new_invoice(
        self, ctx: _InvoiceIssueContext
    ) -> "AbstractBillingInvoice":
        """
        Allocate the series number, validate, save, and enqueue invoice PDF render.
        """
        number = ctx.series.allocate_number()
        payload = self._validate_invoice_payload({**ctx.base_payload, "number": number})
        doc = Invoice(
            series=ctx.series,
            template=ctx.template,
            issuer=ctx.issuer_party,
            recipient=ctx.recipient_party,
            currency=ctx.currency,
            due_date=ctx.due_date,
            status=BillingInvoiceStatus.ISSUED,
            grand_total=ctx.grand_total,
            issued_at=ctx.issued_at,
            number=number,
            payload=payload,
        )
        if ctx.client_id is not None:
            doc.pk = ctx.client_id
        try:
            doc.full_clean()
        except DjangoValidationError as exc:
            raise BillingValidationError(str(exc)) from exc
        doc.save()
        doc.enqueue_render_document()
        return doc

    def _resolve_receipt_parties_and_currency(
        self,
        data: Mapping[str, object],
    ) -> tuple[
        "AbstractBillingInvoice | None",
        dict[str, object],
        "AbstractBillingParty | None",
        dict[str, object],
        "AbstractBillingParty | None",
        str,
        dict[str, object] | None,
    ]:
        """
        Resolve receipt party snapshots, currency, and optional invoice reference.
        """
        invoice_id = data.get("invoice")
        if invoice_id is not None:
            return self._resolve_from_linked_invoice(invoice_id, data)

        if (
            not data.get("issuer")
            or not data.get("recipient")
            or not data.get("currency")
        ):
            raise BillingValidationError(
                "issuer, recipient, and currency are required when invoice is omitted."
            )
        issuer_snap, issuer_party = self.resolve_party_snapshot(data["issuer"])  # type: ignore[arg-type]
        recipient_snap, recipient_party = self.resolve_party_snapshot(data["recipient"])  # type: ignore[arg-type]
        return (
            None,
            issuer_snap,
            issuer_party,
            recipient_snap,
            recipient_party,
            str(data["currency"]),
            None,
        )

    def _resolve_from_linked_invoice(
        self,
        raw_invoice_id: object,
        data: Mapping[str, object],
    ) -> tuple[
        "AbstractBillingInvoice",
        dict[str, object],
        "AbstractBillingParty | None",
        dict[str, object],
        "AbstractBillingParty | None",
        str,
        dict[str, object],
    ]:
        """
        Populate receipt party snapshots, currency, and ``invoice_ref`` from an invoice.
        """
        parsed_id = self._parse_uuid(raw_invoice_id, "invoice")
        invoice = (
            Invoice.available_objects.select_related("issuer", "recipient")
            .filter(pk=parsed_id)
            .first()
        )
        if invoice is None:
            raise BillingNotFoundError(f"Invoice '{parsed_id}' not found.")
        if data.get("lines"):
            raise BillingValidationError(
                "Receipt lines are allowed only when invoice is not provided."
            )
        invoice_ref = InvoiceRef(
            number=invoice.number or "",
            grand_total=invoice.grand_total,
        ).model_dump(mode="json")
        return (
            invoice,
            invoice.payload["issuer"],
            invoice.issuer,
            invoice.payload["recipient"],
            invoice.recipient,
            invoice.currency,
            invoice_ref,
        )

    def _validate_receipt_payload(
        self, raw_payload: Mapping[str, object]
    ) -> dict[str, object]:
        """
        Validate a receipt payload dict with ``ReceiptPayload``.
        """
        try:
            validated = ReceiptPayload.model_validate(raw_payload)
        except pydantic.ValidationError as exc:
            raise BillingValidationError(self._format_pydantic_error(exc)) from exc
        return validated.model_dump(mode="json")

    def _build_receipt_lines(
        self,
        raw_lines: Sequence[Mapping[str, object]] | None,
        issuer_id: UUID | None,
        effective_date: date,
    ) -> list[dict[str, object]]:
        """
        Compute validated lines for a standalone receipt, or return an empty list.
        """
        if not raw_lines:
            return []
        lines, _, _ = self.calculate_invoice_lines_and_totals(
            raw_lines, issuer_id, effective_date
        )
        return lines

    @staticmethod
    def _check_invoice_payment_bounds(
        invoice: "AbstractBillingInvoice",
        amount_paid: Decimal,
        currency: str,
        existing_receipt_id: UUID | None,
    ) -> None:
        """
        Validate receipt currency and reject overpayments against a linked invoice.
        """
        if currency != invoice.currency:
            raise BillingValidationError(
                f"Receipt currency '{currency}' must match invoice currency '{invoice.currency}'."
            )
        qs = Receipt.objects.filter(invoice_id=invoice.pk)
        if existing_receipt_id is not None:
            qs = qs.exclude(pk=existing_receipt_id)
        already_paid: Decimal = qs.aggregate(total=Sum("amount_paid"))[
            "total"
        ] or Decimal("0")
        remaining = invoice.grand_total - already_paid
        if amount_paid > remaining:
            raise BillingValidationError(
                f"Payment amount {amount_paid} exceeds invoice remaining balance {remaining}."
            )

    def _prepare_receipt_context(
        self, data: Mapping[str, object]
    ) -> _ReceiptIssueContext:
        """
        Resolve all references and canonical payloads for a receipt request.
        """
        payment_ref = str(data["payment_ref"])
        client_id = (
            self._parse_uuid(data["id"], "id")
            if data.get("id")
            else self.receipt_id_for_payment_ref(payment_ref)
        )
        series = self._resolve_series(data["series"], BillingDocumentType.RECEIPT)
        template = self._resolve_template(
            data["template"], BillingTemplateInterfaceType.RECEIPT
        )
        (
            invoice,
            issuer_snap,
            issuer_party,
            recipient_snap,
            recipient_party,
            currency,
            invoice_ref,
        ) = self._resolve_receipt_parties_and_currency(data)
        issued_at: datetime = data.get("issued_at") or timezone.now()  # type: ignore[assignment]
        lines = self._build_receipt_lines(
            data.get("lines"),  # type: ignore[arg-type]
            issuer_party.pk if issuer_party else None,
            issued_at.date(),
        )
        amount_paid = self._to_decimal(data["amount_paid"], "amount_paid")
        if data.get("currency") and invoice is not None:
            currency = str(data["currency"])
        payment_method = str(data.get("payment_method") or "")
        base_payload = self._validate_receipt_payload(
            {
                "schema_version": 1,
                "number": None,
                "issued_at": issued_at,
                "issuer": issuer_snap,
                "recipient": recipient_snap,
                "currency": currency,
                "amount_paid": amount_paid,
                "payment_ref": payment_ref,
                "payment_method": payment_method or None,
                "paid_at": data["paid_at"],
                "invoice_ref": invoice_ref,
                "lines": lines,
                "locale": data.get("locale") or "en-IN",
                "notes": data.get("notes") or None,
            }
        )
        return _ReceiptIssueContext(
            client_id=client_id,
            series=series,
            template=template,
            invoice=invoice,
            issuer_party=issuer_party,
            recipient_party=recipient_party,
            currency=currency,
            amount_paid=amount_paid,
            payment_ref=payment_ref,
            payment_method=payment_method,
            paid_at=data["paid_at"],  # type: ignore[arg-type]
            issued_at=issued_at,
            base_payload=base_payload,
            canonical_payload=self._normalize_payload_for_compare(base_payload),
        )

    @staticmethod
    def _check_existing_receipt(
        ctx: _ReceiptIssueContext,
    ) -> "AbstractBillingReceipt | None":
        """
        Return an existing receipt for matching idempotent retries, or raise 409.
        """
        existing = Receipt.objects.select_for_update().filter(pk=ctx.client_id).first()
        if existing is None:
            existing = (
                Receipt.objects.select_for_update()
                .filter(payment_ref=ctx.payment_ref)
                .first()
            )
        if existing is None:
            return None
        invoice_id = ctx.invoice.pk if ctx.invoice else None
        matches = (
            existing.payment_ref == ctx.payment_ref
            and existing.amount_paid == ctx.amount_paid
            and existing.currency == ctx.currency
            and existing.invoice_id == invoice_id
            and existing.series_id == ctx.series.pk
            and existing.template_id == ctx.template.pk
        )
        if not matches:
            raise BillingConflictError(
                f"Receipt for payment_ref '{ctx.payment_ref}' already exists with conflicting data."
            )
        return existing

    def _persist_new_receipt(
        self, ctx: _ReceiptIssueContext
    ) -> "AbstractBillingReceipt":
        """
        Allocate the series number, validate, save, and enqueue receipt PDF render.
        """
        number = ctx.series.allocate_number()
        payload = self._validate_receipt_payload({**ctx.base_payload, "number": number})
        doc = Receipt(
            series=ctx.series,
            template=ctx.template,
            invoice=ctx.invoice,
            issuer=ctx.issuer_party,
            recipient=ctx.recipient_party,
            currency=ctx.currency,
            amount_paid=ctx.amount_paid,
            payment_ref=ctx.payment_ref,
            payment_method=ctx.payment_method,
            paid_at=ctx.paid_at,
            issued_at=ctx.issued_at,
            number=number,
            payload=payload,
        )
        doc.pk = ctx.client_id
        try:
            doc.full_clean()
        except DjangoValidationError as exc:
            raise BillingValidationError(str(exc)) from exc
        doc.save()
        doc.enqueue_render_document()
        return doc


_default_issuance_service = BillingIssuanceService()

receipt_id_for_payment_ref = _default_issuance_service.receipt_id_for_payment_ref
resolve_party_snapshot = _default_issuance_service.resolve_party_snapshot
calculate_invoice_lines_and_totals = (
    _default_issuance_service.calculate_invoice_lines_and_totals
)
issue_invoice = _default_issuance_service.issue_invoice
issue_receipt = _default_issuance_service.issue_receipt
