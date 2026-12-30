"""
Tests for billing PDF rendering, Babel filters, URL policy, and sandbox safety.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from core.apps.billing.factories import InvoiceTemplateFactory
from core.apps.billing.rendering import (
    InvalidPayloadError,
    TemplateRenderError,
    billing_url_fetcher,
    format_date,
    generate_pdf,
    money,
    number,
)

TEMPLATES_DIR = Path("core/apps/billing/templates_default")


def _sample_invoice(
    *,
    currency: str = "USD",
    locale: str = "en_US",
    line_count: int = 1,
    description: str = "Enterprise License",
    shipping_address: dict[str, object] | None = None,
    taxes: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """
    Build a valid invoice payload dictionary for rendering tests.
    """
    unit_price = Decimal("1234.56")
    lines = [
        {
            "description": f"{description} #{idx}" if line_count > 1 else description,
            "quantity": Decimal("1"),
            "unit_price": unit_price,
            "taxes": [],
        }
        for idx in range(1, line_count + 1)
    ]
    subtotal = unit_price * line_count
    tax_total = Decimal("0.00") if not taxes else Decimal(str(taxes[0]["amount"]))
    return {
        "schema_version": 1,
        "number": "INV-2026-0042",
        "issued_at": datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc),
        "due_date": date(2027, 1, 26),
        "issuer": {
            "name": "Workspace Inc.",
            "address": {"line1": "548 Market Street", "country": "US"},
            "email": "billing@workspace.inc",
        },
        "recipient": {
            "name": "ACME Technologies Ltd.",
            "address": {"line1": "2200 Mission College Blvd", "country": "US"},
        },
        "shipping_address": shipping_address,
        "currency": currency,
        "lines": lines,
        "taxes": taxes or [],
        "totals": {
            "subtotal": subtotal,
            "tax_total": tax_total,
            "round_off": Decimal("0"),
            "grand_total": subtotal + tax_total,
        },
        "locale": locale,
        "notes": "Thank you.",
    }


def _seed_default_templates() -> tuple[object, object]:
    """
    Create base_template and invoice template rows from templates_default/.
    """
    base = InvoiceTemplateFactory(
        interface_type="base_template",
        name="default",
        template=(TEMPLATES_DIR / "base_template.jinja").read_text(encoding="utf-8"),
    )
    invoice = InvoiceTemplateFactory(
        interface_type="invoice",
        name="default",
        template=(TEMPLATES_DIR / "invoice.jinja").read_text(encoding="utf-8"),
    )
    return base, invoice


class TestBillingFormattingFilters:
    """
    Verify locale-aware Babel formatting for required currencies and dates.
    """

    @pytest.mark.parametrize(
        ("amount", "currency", "locale", "expected_fragment"),
        [
            (Decimal("1234.56"), "USD", "en_US", "$1,234.56"),
            (Decimal("123456.78"), "INR", "en_IN", "1,23,456.78"),
            (Decimal("1234"), "JPY", "ja_JP", "1,234"),
            (Decimal("1234.567"), "KWD", "en_US", "1,234.567"),
        ],
    )
    def test_money_filter_formats_currency_by_locale(
        self,
        amount: Decimal,
        currency: str,
        locale: str,
        expected_fragment: str,
    ) -> None:
        """
        Format USD, INR, JPY, and KWD using Babel CLDR rules.
        """
        formatted = money(amount, currency, locale)
        assert expected_fragment in formatted

    def test_date_and_number_filters(self) -> None:
        """
        Format ISO dates and grouped numbers with Babel.
        """
        assert "2026" in format_date("2026-12-27", "en_US")
        assert number(Decimal("100000"), "en_IN") == "1,00,000"


@pytest.mark.django_db
class TestBillingUrlFetcherAndSandbox:
    """
    Verify URL allowlisting and Jinja sandbox restrictions.
    """

    def test_blocks_external_http_url(self) -> None:
        """
        Reject arbitrary external HTTP(S) URLs during rendering.
        """
        with pytest.raises(TemplateRenderError, match="Blocked external URL"):
            billing_url_fetcher("https://example.com/evil.png")

    def test_blocks_static_path_traversal(self) -> None:
        """
        Reject static paths containing parent directory traversal.
        """
        with pytest.raises(TemplateRenderError, match="Invalid static asset path"):
            billing_url_fetcher("/static/../secret.txt")

    def test_allows_data_uri(self) -> None:
        """
        Allow inline data URIs through WeasyPrint's built-in handler.
        """
        result = billing_url_fetcher("data:text/plain;base64,SGVsbG8=")
        assert result["mime_type"] == "text/plain"

    def test_invalid_payload_raises_invalid_payload_error(self) -> None:
        """
        Fail fast with InvalidPayloadError for bad payloads.
        """
        template = InvoiceTemplateFactory()
        with pytest.raises(InvalidPayloadError):
            generate_pdf("invoice", {"bad": True}, template)

    def test_sandbox_blocks_unsafe_dunder_access(self) -> None:
        """
        Reject unsafe Jinja attribute traversal inside the template sandbox.
        """
        template = InvoiceTemplateFactory(template="<p>{{ ().__class__.__mro__ }}</p>")
        with pytest.raises(TemplateRenderError):
            generate_pdf("invoice", _sample_invoice(), template)

    def test_generate_pdf_extracts_text_for_variants(self) -> None:
        """
        Verify rendered PDF text with PyMuPDF for currencies, non-Latin script,
        optional shipping/taxes, and 100+ lines.
        """
        pymupdf = pytest.importorskip("pymupdf")
        _, invoice_template = _seed_default_templates()

        cases = [
            _sample_invoice(currency="INR", locale="en_IN"),
            _sample_invoice(currency="JPY", locale="ja_JP"),
            _sample_invoice(currency="KWD", locale="en_US"),
            _sample_invoice(
                currency="INR",
                locale="hi_IN",
                description="सॉफ्टवेयर लाइसेंस",
            ),
            _sample_invoice(
                currency="USD",
                locale="en_US",
                line_count=105,
                shipping_address=None,
                taxes=[],
            ),
        ]

        for payload in cases:
            pdf_bytes = generate_pdf("invoice", payload, invoice_template)
            assert pdf_bytes.startswith(b"%PDF")
            with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
                text = "\n".join(page.get_text() for page in doc)
            assert "INV-2026-0042" in text
            if len(payload["lines"]) == 105:
                assert "#105" in text
