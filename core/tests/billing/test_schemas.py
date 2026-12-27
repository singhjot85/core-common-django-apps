"""
Unit tests for frozen Pydantic v2 billing payload schemas.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from core.apps.billing.schemas import InvoicePayload, ReceiptPayload


def _party(name: str = "Workspace Inc.", country: str = "US") -> dict[str, object]:
    """
    Build a minimal valid party snapshot dict for schema tests.
    """
    return {
        "name": name,
        "address": {"line1": "548 Market Street", "country": country},
    }


def _invoice_payload(**overrides: object) -> dict[str, object]:
    """
    Build a minimal valid invoice payload dict.
    """
    base: dict[str, object] = {
        "schema_version": 1,
        "issuer": _party(),
        "recipient": _party("ACME Ltd.", "IN"),
        "currency": "INR",
        "due_date": date(2027, 1, 26),
        "lines": [
            {
                "description": "Enterprise Plan",
                "quantity": Decimal("1"),
                "unit_price": Decimal("1200.00"),
                "taxes": [],
            }
        ],
        "taxes": [],
        "totals": {
            "subtotal": Decimal("1200.00"),
            "tax_total": Decimal("0.00"),
            "round_off": Decimal("0.00"),
            "grand_total": Decimal("1200.00"),
        },
        "locale": "en_IN",
    }
    base.update(overrides)
    return base


def _receipt_payload(**overrides: object) -> dict[str, object]:
    """
    Build a minimal valid receipt payload dict.
    """
    base: dict[str, object] = {
        "schema_version": 1,
        "issuer": _party(),
        "recipient": _party("ACME Ltd.", "US"),
        "currency": "USD",
        "amount_paid": Decimal("100.00"),
        "payment_ref": "ch_12345",
        "paid_at": datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc),
        "locale": "en_US",
    }
    base.update(overrides)
    return base


class TestBillingSchemas:
    """
    Verify immutability, strict Decimal rules, and structural constraints.
    """

    def test_valid_invoice_payload_is_frozen(self) -> None:
        """
        Parse a valid invoice payload and reject attribute mutation.
        """
        parsed = InvoicePayload.model_validate(_invoice_payload())
        assert parsed.totals.grand_total == Decimal("1200.00")

        with pytest.raises(ValidationError):
            parsed.currency = "USD"  # type: ignore[misc]

    def test_extra_fields_are_forbidden(self) -> None:
        """
        Reject unknown fields on payload schemas.
        """
        with pytest.raises(ValidationError):
            InvoicePayload.model_validate(_invoice_payload(unexpected="nope"))

    def test_float_money_is_rejected(self) -> None:
        """
        Reject Python float values for monetary fields.
        """
        payload = _invoice_payload(
            totals={
                "subtotal": 1200.0,
                "tax_total": Decimal("0.00"),
                "round_off": Decimal("0.00"),
                "grand_total": Decimal("1200.00"),
            }
        )
        with pytest.raises(ValidationError, match="Float values are forbidden"):
            InvoicePayload.model_validate(payload)

    def test_non_positive_line_quantity_is_rejected(self) -> None:
        """
        Require line quantities strictly greater than zero.
        """
        payload = _invoice_payload(
            lines=[
                {
                    "description": "Bad Line",
                    "quantity": Decimal("0"),
                    "unit_price": Decimal("10.00"),
                }
            ]
        )
        with pytest.raises(ValidationError, match="greater than zero"):
            InvoicePayload.model_validate(payload)

    def test_receipt_rejects_lines_when_invoice_ref_present(self) -> None:
        """
        Disallow standalone line items on a receipt linked to an invoice.
        """
        payload = _receipt_payload(
            invoice_ref={"number": "INV-1", "grand_total": Decimal("100.00")},
            lines=[
                {
                    "description": "Should fail",
                    "quantity": Decimal("1"),
                    "unit_price": Decimal("100.00"),
                }
            ],
        )
        with pytest.raises(ValidationError, match="invoice_ref is null"):
            ReceiptPayload.model_validate(payload)

    def test_unsupported_schema_version_is_rejected(self) -> None:
        """
        Reject payload versions not matching schema_version literal 1.
        """
        with pytest.raises(ValidationError):
            InvoicePayload.model_validate(_invoice_payload(schema_version=99))
