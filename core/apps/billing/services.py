"""
Business logic for billing issuance, party resolution, and tax calculation.

Views call these helpers instead of mutating financial document rows directly.
All tax calculation is isolated in ``calculate_invoice_lines_and_totals`` so a
future tax-regime engine can replace it without changing API views.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import TYPE_CHECKING
from uuid import UUID

import pydantic
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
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


class BillingServiceError(Exception):
    """
    Base exception for domain errors raised by billing service functions.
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
    Raised on idempotency mismatches or duplicate payment references (HTTP 409).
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

    client_id: UUID | None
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


def _quantize_money(value: Decimal) -> Decimal:
    """
    Round a decimal monetary amount to two decimal places using ROUND_HALF_UP.
    """
    return value.quantize(MONEY_QUANTIZER, rounding=ROUND_HALF_UP)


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


def _format_pydantic_error(exc: pydantic.ValidationError) -> str:
    """
    Format a Pydantic validation error into a single concise message.
    """
    messages = [
        f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
        for err in exc.errors()
    ]
    return "; ".join(messages) or "Invalid billing payload."


def resolve_party_snapshot(
    spec: Mapping[str, object],
) -> tuple[dict[str, object], "AbstractBillingParty | None"]:
    """
    Resolve a party specification into a validated ``PartySnapshot`` dict.

    Accepts either ``{"party_id": "<uuid>"}`` (resolved from the active tenant
    schema) or an inline snapshot mapping matching ``PartySnapshot``.

    Args:
        spec (Mapping[str, object]): Party reference or inline snapshot data.

    Returns:
        tuple[dict[str, object], AbstractBillingParty | None]: Validated JSON
            snapshot dictionary and the resolved ``Party`` instance (or ``None``
            for inline snapshots).

    Raises:
        BillingNotFoundError: ``party_id`` does not match an active party.
        BillingValidationError: Invalid UUID or snapshot schema mismatch.
    """
    if not isinstance(spec, Mapping):
        raise BillingValidationError("Party specification must be an object.")

    if "party_id" in spec:
        return _resolve_party_by_id(spec["party_id"])

    try:
        snapshot = PartySnapshot.model_validate(spec)
    except pydantic.ValidationError as exc:
        raise BillingValidationError(_format_pydantic_error(exc)) from exc
    return snapshot.model_dump(mode="json"), None


def _resolve_party_by_id(
    raw_party_id: object,
) -> tuple[dict[str, object], "AbstractBillingParty"]:
    """
    Load an active party and its tax IDs into a frozen snapshot dictionary.
    """
    party_id = _parse_uuid(raw_party_id, "party_id")
    party = (
        Party.available_objects.prefetch_related("tax_ids").filter(pk=party_id).first()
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
        raise BillingValidationError(_format_pydantic_error(exc)) from exc
    return snapshot.model_dump(mode="json"), party


def _load_valid_tax_rates(
    tax_rate_ids: Sequence[object],
    issuer_id: UUID | None,
    effective_date: date,
) -> list["AbstractBillingTaxRate"]:
    """
    Fetch and validate tax rates are active, effective, and usable by the issuer.
    """
    if not tax_rate_ids:
        return []

    parsed_ids = [_parse_uuid(rate_id, "tax_rate_ids") for rate_id in tax_rate_ids]
    rate_map = {
        rate.pk: rate for rate in TaxRate.available_objects.filter(pk__in=parsed_ids)
    }
    rates: list["AbstractBillingTaxRate"] = []
    for rate_id in parsed_ids:
        rate = rate_map.get(rate_id)
        if rate is None:
            raise BillingNotFoundError(f"Tax rate '{rate_id}' not found.")
        _validate_tax_rate_eligibility(rate, issuer_id, effective_date)
        rates.append(rate)
    return rates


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
    taxable_amount: Decimal,
    rates: Sequence["AbstractBillingTaxRate"],
) -> list[dict[str, object]]:
    """
    Calculate flat-percentage ``TaxLine`` dicts for one line item.
    """
    line_taxes: list[dict[str, object]] = []
    for rate in rates:
        tax_amount = _quantize_money(taxable_amount * rate.rate / HUNDRED)
        tax_line = TaxLine(
            name=rate.name,
            tax_type=rate.tax_type,
            rate=rate.rate,
            taxable_amount=taxable_amount,
            amount=tax_amount,
        )
        line_taxes.append(tax_line.model_dump(mode="json"))
    return line_taxes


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


def calculate_invoice_lines_and_totals(
    lines: Sequence[Mapping[str, object]],
    issuer_id: UUID | None,
    effective_date: date,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
    """
    Compute validated invoice lines, aggregated tax lines, and totals.

    Applies flat-percentage tax rates rounded to two decimal places using
    ``ROUND_HALF_UP`` with ``round_off`` fixed at ``0.00``.

    Args:
        lines (Sequence[Mapping[str, object]]): Raw input line dictionaries.
        issuer_id (UUID | None): Resolved issuer party ID, or ``None`` for
            inline issuers (which may use global rates only).
        effective_date (date): Issue date used to validate rate date windows.

    Returns:
        tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
            Serialized ``Line`` list, aggregated ``TaxLine`` list, and
            serialized ``Totals`` dictionary.

    Raises:
        BillingNotFoundError: Referenced tax rate does not exist.
        BillingValidationError: Rate is inactive, expired, wrong issuer, or
            line data fails schema validation.
    """
    if not lines:
        raise BillingValidationError("At least one line item is required.")

    computed_lines: list[dict[str, object]] = []
    tax_buckets: dict[tuple[str, str, Decimal], list[Decimal]] = {}
    subtotal = Decimal("0.00")
    tax_total = Decimal("0.00")

    for raw_line in lines:
        quantity = _to_decimal(raw_line["quantity"], "quantity")
        unit_price = _to_decimal(raw_line["unit_price"], "unit_price")
        taxable_amount = _quantize_money(quantity * unit_price)
        rates = _load_valid_tax_rates(
            raw_line.get("tax_rate_ids") or (), issuer_id, effective_date
        )
        line_taxes = _compute_line_taxes(taxable_amount, rates)
        subtotal += taxable_amount
        tax_total += _accumulate_tax_buckets(line_taxes, tax_buckets)
        computed_lines.append(
            _build_line_dict(raw_line, quantity, unit_price, line_taxes)
        )

    return (
        computed_lines,
        _build_summary_taxes(tax_buckets),
        _build_totals_dict(subtotal, tax_total),
    )


def _build_line_dict(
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
        raise BillingValidationError(_format_pydantic_error(exc)) from exc
    return line.model_dump(mode="json")


def _build_summary_taxes(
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
            taxable_amount=_quantize_money(amounts[0]),
            amount=_quantize_money(amounts[1]),
        ).model_dump(mode="json")
        for (name, tax_type, rate), amounts in sorted(tax_buckets.items())
    ]


def _build_totals_dict(subtotal: Decimal, tax_total: Decimal) -> dict[str, object]:
    """
    Build quantized document totals with ``round_off`` set to zero.
    """
    rounded_subtotal = _quantize_money(subtotal)
    rounded_tax = _quantize_money(tax_total)
    round_off = Decimal("0.00")
    grand_total = _quantize_money(rounded_subtotal + rounded_tax + round_off)
    return Totals(
        subtotal=rounded_subtotal,
        tax_total=rounded_tax,
        round_off=round_off,
        grand_total=grand_total,
    ).model_dump(mode="json")


def _canonicalize_value(value: object) -> object:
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
        result = {str(k): _canonicalize_value(v) for k, v in sorted(value.items())}
    elif isinstance(value, (list, tuple)):
        result = [_canonicalize_value(item) for item in value]
    return result


def _normalize_payload_for_compare(payload: Mapping[str, object]) -> dict[str, object]:
    """
    Strip server-assigned volatile keys before comparing idempotent payloads.
    """
    ignored = {"number", "issued_at"}
    return {
        str(key): _canonicalize_value(value)
        for key, value in sorted(payload.items())
        if key not in ignored
    }


def _resolve_series(
    raw_series_id: object,
    expected_doc_type: str,
) -> "AbstractBillingDocumentSeries":
    """
    Fetch an active document series and confirm its ``doc_type`` matches.
    """
    series_id = _parse_uuid(raw_series_id, "series")
    series = DocumentSeries.available_objects.filter(pk=series_id).first()
    if series is None:
        raise BillingNotFoundError(f"Document series '{series_id}' not found.")
    if series.doc_type != expected_doc_type:
        raise BillingValidationError(
            f"Series '{series_id}' has doc_type '{series.doc_type}', expected '{expected_doc_type}'."
        )
    return series


def _resolve_template(
    raw_template_id: object,
    expected_interface_type: str,
) -> "AbstractBillingInvoiceTemplate":
    """
    Fetch an active template and confirm its ``interface_type`` matches.
    """
    template_id = _parse_uuid(raw_template_id, "template")
    template = InvoiceTemplate.available_objects.filter(pk=template_id).first()
    if template is None:
        raise BillingNotFoundError(f"Template '{template_id}' not found.")
    if template.interface_type != expected_interface_type:
        raise BillingValidationError(
            f"Template '{template_id}' has interface_type '{template.interface_type}', "
            f"expected '{expected_interface_type}'."
        )
    return template


def _validate_invoice_payload(raw_payload: Mapping[str, object]) -> dict[str, object]:
    """
    Validate an invoice payload dict with ``InvoicePayload``.
    """
    try:
        validated = InvoicePayload.model_validate(raw_payload)
    except pydantic.ValidationError as exc:
        raise BillingValidationError(_format_pydantic_error(exc)) from exc
    return validated.model_dump(mode="json")


def _prepare_invoice_context(data: Mapping[str, object]) -> _InvoiceIssueContext:
    """
    Resolve all references, totals, and canonical payloads for an invoice request.
    """
    client_id = _parse_uuid(data["id"], "id") if data.get("id") else None
    series = _resolve_series(data["series"], BillingDocumentType.INVOICE)
    template = _resolve_template(data["template"], BillingTemplateInterfaceType.INVOICE)
    issuer_snap, issuer_party = resolve_party_snapshot(data["issuer"])  # type: ignore[arg-type]
    recipient_snap, recipient_party = resolve_party_snapshot(data["recipient"])  # type: ignore[arg-type]
    issued_at: datetime = data.get("issued_at") or timezone.now()  # type: ignore[assignment]
    lines, taxes, totals = calculate_invoice_lines_and_totals(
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
    base_payload = _validate_invoice_payload(raw_payload)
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
        canonical_payload=_normalize_payload_for_compare(base_payload),
    )


def _check_existing_invoice(
    ctx: _InvoiceIssueContext,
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
        and _normalize_payload_for_compare(existing.payload) == ctx.canonical_payload
    )
    if not matches:
        raise BillingConflictError(
            f"Invoice '{ctx.client_id}' already exists with a different payload."
        )
    return existing


def _persist_new_invoice(ctx: _InvoiceIssueContext) -> "AbstractBillingInvoice":
    """
    Allocate the series number, validate, save, and enqueue invoice PDF render.
    """
    number = ctx.series.allocate_number()
    payload = _validate_invoice_payload({**ctx.base_payload, "number": number})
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


def issue_invoice(
    data: Mapping[str, object],
) -> tuple["AbstractBillingInvoice", bool]:
    """
    Atomically issue an invoice with client-supplied ``id`` idempotency.

    Resolves party snapshots, computes flat-percentage taxes and totals,
    validates ``InvoicePayload``, allocates the next series number, persists
    the invoice, and queues asynchronous PDF rendering after commit.

    Side effects:
    - Locks and increments ``DocumentSeries.next_value`` inside the transaction.
    - Inserts one ``Invoice`` row.
    - Enqueues ``render_document_pdf`` via ``on_commit``.

    Args:
        data (Mapping[str, object]): Validated request payload from the API.

    Returns:
        tuple[AbstractBillingInvoice, bool]: ``(invoice, True)`` on creation,
            or ``(existing, False)`` on an identical idempotent retry.

    Raises:
        BillingNotFoundError: Referenced series, template, party, or tax rate
            does not exist.
        BillingValidationError: Payload, series/template type, or tax rate rules
            fail validation.
        BillingConflictError: Client-supplied ``id`` already exists with a
            different canonical payload.
    """
    ctx = _prepare_invoice_context(data)
    try:
        with transaction.atomic():
            existing = _check_existing_invoice(ctx)
            if existing is not None:
                return existing, False
            return _persist_new_invoice(ctx), True
    except IntegrityError as exc:
        existing = _check_existing_invoice(ctx)
        if existing is not None:
            return existing, False
        raise BillingConflictError(
            "Could not issue invoice due to a conflict."
        ) from exc


def _resolve_receipt_parties_and_currency(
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
        return _resolve_from_linked_invoice(invoice_id, data)

    if not data.get("issuer") or not data.get("recipient") or not data.get("currency"):
        raise BillingValidationError(
            "issuer, recipient, and currency are required when invoice is omitted."
        )
    issuer_snap, issuer_party = resolve_party_snapshot(data["issuer"])  # type: ignore[arg-type]
    recipient_snap, recipient_party = resolve_party_snapshot(data["recipient"])  # type: ignore[arg-type]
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
    parsed_id = _parse_uuid(raw_invoice_id, "invoice")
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


def _validate_receipt_payload(raw_payload: Mapping[str, object]) -> dict[str, object]:
    """
    Validate a receipt payload dict with ``ReceiptPayload``.
    """
    try:
        validated = ReceiptPayload.model_validate(raw_payload)
    except pydantic.ValidationError as exc:
        raise BillingValidationError(_format_pydantic_error(exc)) from exc
    return validated.model_dump(mode="json")


def _build_receipt_lines(
    raw_lines: Sequence[Mapping[str, object]] | None,
    issuer_id: UUID | None,
    effective_date: date,
) -> list[dict[str, object]]:
    """
    Compute validated lines for a standalone receipt, or return an empty list.
    """
    if not raw_lines:
        return []
    lines, _, _ = calculate_invoice_lines_and_totals(
        raw_lines, issuer_id, effective_date
    )
    return lines


def _prepare_receipt_context(data: Mapping[str, object]) -> _ReceiptIssueContext:
    """
    Resolve all references and canonical payloads for a receipt request.
    """
    client_id = _parse_uuid(data["id"], "id") if data.get("id") else None
    series = _resolve_series(data["series"], BillingDocumentType.RECEIPT)
    template = _resolve_template(data["template"], BillingTemplateInterfaceType.RECEIPT)
    (
        invoice,
        issuer_snap,
        issuer_party,
        recipient_snap,
        recipient_party,
        currency,
        invoice_ref,
    ) = _resolve_receipt_parties_and_currency(data)
    issued_at: datetime = data.get("issued_at") or timezone.now()  # type: ignore[assignment]
    lines = _build_receipt_lines(
        data.get("lines"),  # type: ignore[arg-type]
        issuer_party.pk if issuer_party else None,
        issued_at.date(),
    )
    amount_paid = _to_decimal(data["amount_paid"], "amount_paid")
    payment_ref = str(data["payment_ref"])
    payment_method = str(data.get("payment_method") or "")
    base_payload = _validate_receipt_payload(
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
        canonical_payload=_normalize_payload_for_compare(base_payload),
    )


def _check_existing_receipt(
    ctx: _ReceiptIssueContext,
) -> "AbstractBillingReceipt | None":
    """
    Return an existing receipt for matching idempotent retries, or raise 409.
    """
    if ctx.client_id is None:
        return None
    existing = Receipt.objects.select_for_update().filter(pk=ctx.client_id).first()
    if existing is None:
        return None
    invoice_id = ctx.invoice.pk if ctx.invoice else None
    matches = (
        existing.series_id == ctx.series.pk
        and existing.template_id == ctx.template.pk
        and existing.invoice_id == invoice_id
        and _normalize_payload_for_compare(existing.payload) == ctx.canonical_payload
    )
    if not matches:
        raise BillingConflictError(
            f"Receipt '{ctx.client_id}' already exists with a different payload."
        )
    return existing


def _persist_new_receipt(ctx: _ReceiptIssueContext) -> "AbstractBillingReceipt":
    """
    Allocate the series number, validate, save, and enqueue receipt PDF render.
    """
    number = ctx.series.allocate_number()
    payload = _validate_receipt_payload({**ctx.base_payload, "number": number})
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
    if ctx.client_id is not None:
        doc.pk = ctx.client_id
    try:
        doc.full_clean()
    except DjangoValidationError as exc:
        raise BillingValidationError(str(exc)) from exc
    doc.save()
    doc.enqueue_render_document()
    return doc


def issue_receipt(
    data: Mapping[str, object],
) -> tuple["AbstractBillingReceipt", bool]:
    """
    Atomically issue a receipt with client-supplied ``id`` idempotency.

    When ``invoice`` is supplied, ``issuer``, ``recipient``, ``currency``, and
    ``invoice_ref`` are auto-populated from that invoice and standalone ``lines``
    are disallowed. Duplicate ``payment_ref`` values with a different ``id``
    raise ``BillingConflictError`` (HTTP 409).

    Side effects:
    - Locks and increments ``DocumentSeries.next_value`` inside the transaction.
    - Inserts one ``Receipt`` row.
    - Enqueues ``render_document_pdf`` via ``on_commit``.

    Args:
        data (Mapping[str, object]): Validated request payload from the API.

    Returns:
        tuple[AbstractBillingReceipt, bool]: ``(receipt, True)`` on creation,
            or ``(existing, False)`` on an identical idempotent retry.

    Raises:
        BillingNotFoundError: Referenced series, template, invoice, or party
            does not exist.
        BillingValidationError: Payload or series/template rules fail.
        BillingConflictError: Client ``id`` conflict or duplicate ``payment_ref``.
    """
    ctx = _prepare_receipt_context(data)
    try:
        with transaction.atomic():
            existing = _check_existing_receipt(ctx)
            if existing is not None:
                return existing, False
            if Receipt.objects.filter(payment_ref=ctx.payment_ref).exists():
                raise BillingConflictError(
                    f"Receipt with payment_ref '{ctx.payment_ref}' already exists."
                )
            return _persist_new_receipt(ctx), True
    except IntegrityError as exc:
        existing = _check_existing_receipt(ctx)
        if existing is not None:
            return existing, False
        raise BillingConflictError(
            f"Receipt with payment_ref '{ctx.payment_ref}' already exists."
        ) from exc
