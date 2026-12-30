"""
Frozen Pydantic v2 payload schemas for billing invoices and receipts.

Every payload carries ``schema_version`` so older stored documents stay
readable across schema revisions. Monetary values use ``Decimal`` and reject
floating-point inputs.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import UUID

import pydantic

from core.utils.registry.class_registry import ClassRegistry, auto_register

PAYLOAD_SCHEMA_REGISTRY = ClassRegistry()


def _reject_float_to_decimal(value: object) -> Decimal:
    """
    Parse monetary and rate values into Decimal while rejecting floats and bools.
    """
    if isinstance(value, bool):
        raise ValueError("Boolean values are not valid decimals.")
    if isinstance(value, float):
        raise ValueError("Float values are forbidden; pass a Decimal or string.")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, str)):
        try:
            return Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError(f"Invalid decimal value: {value!r}") from exc
    raise ValueError(f"Expected Decimal, int, or str; got {type(value).__name__}.")


StrictDecimal = Annotated[Decimal, pydantic.BeforeValidator(_reject_float_to_decimal)]
ISOAlpha2 = Annotated[
    str, pydantic.Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
]
ISOCurrency = Annotated[
    str, pydantic.Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
]


class BillingSchema(pydantic.BaseModel):
    """
    Shared immutable base for every billing payload schema.
    """

    model_config = pydantic.ConfigDict(extra="forbid", frozen=True)


class Address(BillingSchema):
    """
    Postal address embedded in a party snapshot or shipping destination.
    """

    line1: str = pydantic.Field(min_length=1)
    line2: str | None = None
    city: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country: ISOAlpha2


class TaxId(BillingSchema):
    """
    Single scheme-value tax identifier embedded in a party snapshot.
    """

    scheme: str = pydantic.Field(min_length=1)
    value: str = pydantic.Field(min_length=1)


class PartySnapshot(BillingSchema):
    """
    Frozen issuer or recipient details stored inside an issued document.
    """

    ref: str | None = None
    name: str = pydantic.Field(min_length=1)
    legal_name: str | None = None
    tax_ids: tuple[TaxId, ...] = ()
    address: Address
    email: str | None = None
    phone: str | None = None


class TaxLine(BillingSchema):
    """
    Frozen tax breakdown line attached to a document or line item.
    """

    name: str = pydantic.Field(min_length=1)
    tax_type: str = pydantic.Field(min_length=1)
    rate: StrictDecimal
    taxable_amount: StrictDecimal
    amount: StrictDecimal


class Line(BillingSchema):
    """
    Single billable item row on an invoice or standalone receipt.
    """

    description: str = pydantic.Field(min_length=1)
    hsn_code: str | None = None
    quantity: StrictDecimal
    unit_price: StrictDecimal
    taxes: tuple[TaxLine, ...] = ()

    @pydantic.field_validator("quantity")
    @classmethod
    def _require_positive_quantity(cls, value: Decimal) -> Decimal:
        """
        Reject zero or negative line quantities.
        """
        if value <= 0:
            raise ValueError("Line quantity must be greater than zero.")
        return value


class Totals(BillingSchema):
    """
    Precomputed financial totals stored with the document.
    """

    subtotal: StrictDecimal
    tax_total: StrictDecimal
    round_off: StrictDecimal = Decimal("0")
    grand_total: StrictDecimal


class InvoiceRef(BillingSchema):
    """
    Frozen reference to an invoice settled by a receipt.
    """

    number: str = pydantic.Field(min_length=1)
    grand_total: StrictDecimal


@auto_register(PAYLOAD_SCHEMA_REGISTRY, key="invoice")
class InvoicePayload(BillingSchema):
    """
    Validated immutable JSON payload for an issued invoice.
    """

    schema_version: Literal[1] = 1
    number: str | None = None
    issued_at: datetime | None = None
    issuer: PartySnapshot
    recipient: PartySnapshot
    shipping_address: Address | None = None
    currency: ISOCurrency
    due_date: date | None = None
    lines: tuple[Line, ...] = pydantic.Field(min_length=1)
    taxes: tuple[TaxLine, ...] = ()
    totals: Totals
    locale: str = pydantic.Field(min_length=2)
    notes: str | None = None


@auto_register(PAYLOAD_SCHEMA_REGISTRY, key="receipt")
class ReceiptPayload(BillingSchema):
    """
    Validated immutable JSON payload for an issued receipt.
    """

    schema_version: Literal[1] = 1
    number: str | None = None
    issued_at: datetime | None = None
    issuer: PartySnapshot
    recipient: PartySnapshot
    currency: ISOCurrency
    amount_paid: StrictDecimal
    payment_ref: str = pydantic.Field(min_length=1)
    payment_method: str | None = None
    paid_at: datetime
    invoice_ref: InvoiceRef | None = None
    lines: tuple[Line, ...] = ()
    locale: str = pydantic.Field(min_length=2)
    notes: str | None = None

    @pydantic.model_validator(mode="after")
    def _validate_lines_only_without_invoice(self) -> "ReceiptPayload":
        """
        Disallow standalone line items when a receipt links to an invoice.
        """
        if self.invoice_ref is not None and self.lines:
            raise ValueError("Receipt lines are allowed only when invoice_ref is null.")
        return self


class PartyRefInput(BillingSchema):
    """
    Reference an existing saved billing party by UUID.
    """

    party_id: UUID


class PaymentInfo(BillingSchema):
    """
    Generic payment input used by callers (such as a payments app) to issue receipts.

    ``payer`` becomes the receipt recipient and ``payee`` becomes the issuer.
    """

    payment_ref: str = pydantic.Field(min_length=1)
    amount: StrictDecimal
    currency: ISOCurrency
    paid_at: datetime
    payment_method: str | None = None
    payer: PartyRefInput | PartySnapshot | None = None
    payee: PartyRefInput | PartySnapshot | None = None
    invoice_id: UUID | None = None
    lines: tuple[dict[str, object], ...] = ()
    series: UUID
    template: UUID | None = None
    locale: str | None = None
    notes: str | None = None

    @pydantic.field_validator("amount")
    @classmethod
    def _require_positive_amount(cls, value: Decimal) -> Decimal:
        """
        Reject zero or negative payment amounts.
        """
        if value <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        return value

    @pydantic.model_validator(mode="after")
    def _validate_invoice_or_parties(self) -> "PaymentInfo":
        """
        Require payer/payee when standalone and forbid lines when linked to an invoice.
        """
        if self.invoice_id is not None and self.lines:
            raise ValueError("Receipt lines are allowed only when invoice_id is null.")
        if self.invoice_id is None and (self.payer is None or self.payee is None):
            raise ValueError("payer and payee are required when invoice_id is null.")
        return self

    def to_service_payload(self) -> dict[str, object]:
        """
        Convert ``PaymentInfo`` into the dictionary shape accepted by ``issue_receipt``.
        """
        data: dict[str, object] = {
            "payment_ref": self.payment_ref,
            "amount_paid": self.amount,
            "currency": self.currency,
            "paid_at": self.paid_at,
            "payment_method": self.payment_method or "",
            "series": self.series,
            "locale": self.locale or "en-IN",
            "notes": self.notes or "",
        }
        if self.template is not None:
            data["template"] = self.template
        if self.invoice_id is not None:
            data["invoice"] = self.invoice_id
        if self.payee is not None:
            data["issuer"] = self.payee.model_dump(mode="json", exclude_none=True)
        if self.payer is not None:
            data["recipient"] = self.payer.model_dump(mode="json", exclude_none=True)
        if self.lines:
            data["lines"] = list(self.lines)
        return data
