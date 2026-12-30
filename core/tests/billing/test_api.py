"""
Unit and API tests for tenant-scoped billing REST endpoints under ``/api/billing/``.
"""

from datetime import date
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator

from core.apps.billing import (
    get_invoice_model,
    get_party_model,
    get_receipt_model,
)
from core.apps.billing.constants import (
    BillingDocumentType,
    BillingPartyType,
    BillingRenderStatus,
    BillingTemplateInterfaceType,
)
from core.apps.billing.factories import (
    DocumentSeriesFactory,
    InvoiceFactory,
    InvoiceTemplateFactory,
    PartyFactory,
    PartyTaxIdFactory,
    ReceiptFactory,
    TaxRateFactory,
)
from core.apps.users.factories import UserFactory

Party = get_party_model()
Invoice = get_invoice_model()
Receipt = get_receipt_model()


def _inline_party(name: str = "Inline Corp", country: str = "IN") -> dict[str, object]:
    """
    Build a minimal valid inline ``PartySnapshot`` payload.
    """
    return {
        "name": name,
        "address": {"line1": "10 Market Street", "country": country},
    }


def _issue_invoice_payload(
    *,
    series_id: str,
    template_id: str,
    issuer: dict[str, object] | None = None,
    recipient: dict[str, object] | None = None,
    lines: list[dict[str, object]] | None = None,
    currency: str = "INR",
    client_id: str | None = None,
) -> dict[str, object]:
    """
    Build a valid payload for ``POST /api/billing/invoices/``.
    """
    payload: dict[str, object] = {
        "series": series_id,
        "template": template_id,
        "issuer": issuer or _inline_party("Issuer Co"),
        "recipient": recipient or _inline_party("Recipient Co"),
        "currency": currency,
        "lines": lines
        or [
            {
                "description": "Consulting",
                "quantity": "1",
                "unit_price": "100.00",
                "tax_rate_ids": [],
            }
        ],
    }
    if client_id is not None:
        payload["id"] = client_id
    return payload


def _issue_receipt_payload(
    *,
    series_id: str,
    template_id: str,
    payment_ref: str = "pay_ref_1",
    amount_paid: str = "100.00",
    invoice_id: str | None = None,
    issuer: dict[str, object] | None = None,
    recipient: dict[str, object] | None = None,
    currency: str | None = None,
    lines: list[dict[str, object]] | None = None,
    client_id: str | None = None,
) -> dict[str, object]:
    """
    Build a valid payload for ``POST /api/billing/receipts/``.
    """
    payload: dict[str, object] = {
        "series": series_id,
        "template": template_id,
        "amount_paid": amount_paid,
        "payment_ref": payment_ref,
        "paid_at": "2026-06-15T10:00:00Z",
    }
    if invoice_id is not None:
        payload["invoice"] = invoice_id
    else:
        payload["issuer"] = issuer or _inline_party("Issuer Co")
        payload["recipient"] = recipient or _inline_party("Recipient Co")
        payload["currency"] = currency or "INR"
    if lines is not None:
        payload["lines"] = lines
    if client_id is not None:
        payload["id"] = client_id
    return payload


@pytest.mark.django_db
class TestBillingAuthentication:
    """
    Ensure all billing REST endpoints reject anonymous requests with 401.
    """

    @pytest.mark.parametrize(
        ("method", "url_name"),
        [
            ("get", "billing-party-list"),
            ("post", "billing-party-list"),
            ("get", "billing-tax-rate-list"),
            ("post", "billing-tax-rate-list"),
            ("get", "billing-template-list"),
            ("post", "billing-template-list"),
            ("get", "billing-series-list"),
            ("post", "billing-series-list"),
            ("get", "billing-invoice-list"),
            ("post", "billing-invoice-list"),
            ("get", "billing-receipt-list"),
            ("post", "billing-receipt-list"),
        ],
    )
    def test_anonymous_collection_requests_return_401(
        self, tenant_client, method: str, url_name: str
    ) -> None:
        """
        Anonymous calls to billing list and create routes return HTTP 401.
        """
        url = reverse(url_name)
        response = getattr(tenant_client, method)(url, {}, format="json")

        assert response.status_code == 401

    def test_anonymous_detail_and_nested_requests_return_401(
        self, tenant_client
    ) -> None:
        """
        Anonymous calls to nested tax-ids, pdf, and rerender routes return 401.
        """
        party = PartyFactory()
        invoice = InvoiceFactory()
        receipt = ReceiptFactory()

        urls = [
            (
                "get",
                reverse("billing-party-tax-id-list", kwargs={"party_pk": party.pk}),
            ),
            ("get", reverse("billing-invoice-pdf", kwargs={"pk": invoice.pk})),
            ("post", reverse("billing-invoice-rerender", kwargs={"pk": invoice.pk})),
            ("get", reverse("billing-receipt-pdf", kwargs={"pk": receipt.pk})),
            ("post", reverse("billing-receipt-rerender", kwargs={"pk": receipt.pk})),
        ]
        for method, url in urls:
            response = getattr(tenant_client, method)(url)
            assert response.status_code == 401


@pytest.mark.django_db
class TestPartyAndTaxIdAPI:
    """
    Verify CRUD, filtering, soft delete, and nested tax-id endpoints for parties.
    """

    def test_party_crud_and_soft_delete(self, tenant_client, auth) -> None:
        """
        Create, list with filters, retrieve, PATCH, and soft-delete a party.
        """
        client = auth(tenant_client)
        PartyFactory(name="Other Vendor", party_type=BillingPartyType.ISSUER)
        create_payload = {
            "party_type": BillingPartyType.RECIPIENT,
            "name": "Acme Buyer",
            "legal_name": "Acme Buyer Pvt Ltd",
            "email": "billing@acme.example",
            "address": {"line1": "42 Park Rd", "country": "IN"},
        }

        create_resp = client.post(
            reverse("billing-party-list"), create_payload, format="json"
        )
        assert create_resp.status_code == 201
        party_id = create_resp.data["id"]

        list_by_type = client.get(
            reverse("billing-party-list"),
            {"party_type": BillingPartyType.RECIPIENT},
        )
        assert list_by_type.status_code == 200
        assert [row["id"] for row in list_by_type.data] == [party_id]

        list_by_search = client.get(
            reverse("billing-party-list"), {"search": "acme.example"}
        )
        assert list_by_search.status_code == 200
        assert [row["id"] for row in list_by_search.data] == [party_id]

        detail_url = reverse("billing-party-detail", kwargs={"pk": party_id})
        get_resp = client.get(detail_url)
        assert get_resp.status_code == 200
        assert get_resp.data["name"] == "Acme Buyer"

        patch_resp = client.patch(detail_url, {"name": "Acme Updated"}, format="json")
        assert patch_resp.status_code == 200
        assert patch_resp.data["name"] == "Acme Updated"

        delete_resp = client.delete(detail_url)
        assert delete_resp.status_code == 204
        party = Party.all_objects.get(pk=party_id)
        assert party.is_removed is True
        assert client.get(detail_url).status_code == 404

    def test_nested_party_tax_ids_list_create_and_duplicate(
        self, tenant_client, auth
    ) -> None:
        """
        List and create nested tax IDs and reject a duplicate scheme with 409.
        """
        client = auth(tenant_client)
        party = PartyFactory()
        url = reverse("billing-party-tax-id-list", kwargs={"party_pk": party.pk})

        create_resp = client.post(
            url, {"scheme": "GSTIN", "value": "29ABCDE1234F1Z5"}, format="json"
        )
        assert create_resp.status_code == 201
        assert create_resp.data["scheme"] == "GSTIN"

        list_resp = client.get(url)
        assert list_resp.status_code == 200
        assert len(list_resp.data) == 1

        dup_resp = client.post(
            url, {"scheme": "GSTIN", "value": "29ZZZZZ9999Z1Z5"}, format="json"
        )
        assert dup_resp.status_code == 409

    def test_nested_party_tax_ids_missing_party_returns_404(
        self, tenant_client, auth
    ) -> None:
        """
        Accessing tax IDs for a nonexistent party returns HTTP 404.
        """
        client = auth(tenant_client)
        url = reverse("billing-party-tax-id-list", kwargs={"party_pk": uuid4()})

        assert client.get(url).status_code == 404


@pytest.mark.django_db
class TestTaxRateAPI:
    """
    Verify tax rate list filters, creation, mutable PATCH, and immutable guards.
    """

    def test_tax_rate_list_filters_and_create(self, tenant_client, auth) -> None:
        """
        Filter tax rates by country, issuer, is_active, and tax_type.
        """
        client = auth(tenant_client)
        issuer = PartyFactory(party_type=BillingPartyType.ISSUER)
        TaxRateFactory(issuer=issuer, country="IN", tax_type="GST", is_active=True)
        TaxRateFactory(issuer=None, country="US", tax_type="SALES", is_active=False)

        create_resp = client.post(
            reverse("billing-tax-rate-list"),
            {
                "issuer": str(issuer.pk),
                "name": "GST 12%",
                "tax_type": "GST",
                "rate": "12.0000",
                "country": "IN",
                "valid_from": "2026-01-01",
                "is_active": True,
            },
            format="json",
        )
        assert create_resp.status_code == 201

        filtered = client.get(
            reverse("billing-tax-rate-list"),
            {
                "country": "in",
                "issuer": str(issuer.pk),
                "is_active": "true",
                "tax_type": "GST",
            },
        )
        assert filtered.status_code == 200
        assert len(filtered.data) == 2

    def test_tax_rate_patch_allows_valid_to_and_is_active(
        self, tenant_client, auth
    ) -> None:
        """
        PATCH updates mutable fields valid_to and is_active.
        """
        client = auth(tenant_client)
        rate = TaxRateFactory(valid_from=date(2026, 1, 1), is_active=True)
        url = reverse("billing-tax-rate-detail", kwargs={"pk": rate.pk})

        response = client.patch(
            url, {"valid_to": "2026-12-31", "is_active": False}, format="json"
        )
        assert response.status_code == 200
        assert response.data["valid_to"] == "2026-12-31"
        assert response.data["is_active"] is False

    @pytest.mark.parametrize(
        ("field", "new_value"),
        [
            ("rate", "5.0000"),
            ("name", "Renamed Rate"),
            ("tax_type", "VAT"),
            ("country", "US"),
            ("valid_from", "2026-02-01"),
            ("issuer", "other"),
        ],
    )
    def test_tax_rate_patch_rejects_immutable_fields(
        self, tenant_client, auth, field: str, new_value: str
    ) -> None:
        """
        PATCH rejects modifications to every immutable tax rate field with 400.
        """
        client = auth(tenant_client)
        issuer = PartyFactory(party_type=BillingPartyType.ISSUER)
        other_issuer = PartyFactory(party_type=BillingPartyType.ISSUER)
        rate = TaxRateFactory(issuer=issuer, valid_from=date(2026, 1, 1))
        url = reverse("billing-tax-rate-detail", kwargs={"pk": rate.pk})
        value = str(other_issuer.pk) if new_value == "other" else new_value

        response = client.patch(url, {field: value}, format="json")

        assert response.status_code == 400
        assert field in response.data


@pytest.mark.django_db
class TestTemplateAndSeriesAPI:
    """
    Verify template immutability and document series list/create endpoints.
    """

    def test_template_list_create_retrieve_and_method_restrictions(
        self, tenant_client, auth
    ) -> None:
        """
        Templates support list filters, create, and retrieve, and reject writes with 405.
        """
        client = auth(tenant_client)
        InvoiceTemplateFactory(
            name="Receipt Std",
            interface_type=BillingTemplateInterfaceType.RECEIPT,
            is_active=False,
        )

        create_resp = client.post(
            reverse("billing-template-list"),
            {
                "name": "Invoice Std",
                "interface_type": BillingTemplateInterfaceType.INVOICE,
                "version": "1.0.0",
                "template": "<p>{{ number }}</p>",
                "is_active": True,
            },
            format="json",
        )
        assert create_resp.status_code == 201
        template_id = create_resp.data["id"]

        list_resp = client.get(
            reverse("billing-template-list"),
            {
                "doc_type": BillingTemplateInterfaceType.INVOICE,
                "name": "Invoice Std",
                "is_active": "true",
            },
        )
        assert list_resp.status_code == 200
        assert [row["id"] for row in list_resp.data] == [template_id]

        detail_url = reverse("billing-template-detail", kwargs={"pk": template_id})
        assert client.get(detail_url).status_code == 200
        assert client.put(detail_url, {}, format="json").status_code == 405
        assert client.patch(detail_url, {}, format="json").status_code == 405
        assert client.delete(detail_url).status_code == 405

    def test_series_list_filters_and_create(self, tenant_client, auth) -> None:
        """
        Create numbering series and filter list by doc_type and issuer.
        """
        client = auth(tenant_client)
        issuer = PartyFactory(party_type=BillingPartyType.ISSUER)
        DocumentSeriesFactory(doc_type=BillingDocumentType.RECEIPT, prefix="REC-")

        create_resp = client.post(
            reverse("billing-series-list"),
            {
                "doc_type": BillingDocumentType.INVOICE,
                "issuer": str(issuer.pk),
                "prefix": "INV-2026-",
            },
            format="json",
        )
        assert create_resp.status_code == 201
        series_id = create_resp.data["id"]

        list_resp = client.get(
            reverse("billing-series-list"),
            {"doc_type": BillingDocumentType.INVOICE, "issuer": str(issuer.pk)},
        )
        assert list_resp.status_code == 200
        assert [row["id"] for row in list_resp.data] == [series_id]


@pytest.mark.django_db
class TestInvoiceAPI:
    """
    Verify invoice issuance, tax math, idempotency, filtering, and immutability.
    """

    def test_invoice_create_inline_and_tax_round_half_up(
        self, tenant_client, auth
    ) -> None:
        """
        Inline invoice computes ROUND_HALF_UP tax to 2dp and returns full payload.
        """
        client = auth(tenant_client)
        series = DocumentSeriesFactory(
            doc_type=BillingDocumentType.INVOICE, prefix="INV-"
        )
        template = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.INVOICE
        )
        tax_rate = TaxRateFactory(
            issuer=None,
            rate=Decimal("18.5000"),
            valid_from=date(2020, 1, 1),
        )
        # 1.00 * 10.01 = 10.01; 10.01 * 18.5% = 1.85185 -> 1.85; 10.03 * 18.5% = 1.85555 -> 1.86
        payload = _issue_invoice_payload(
            series_id=str(series.pk),
            template_id=str(template.pk),
            lines=[
                {
                    "description": "Item A",
                    "quantity": "1",
                    "unit_price": "10.03",
                    "tax_rate_ids": [str(tax_rate.pk)],
                }
            ],
        )

        response = client.post(reverse("billing-invoice-list"), payload, format="json")

        assert response.status_code == 201
        assert response.data["number"].startswith("INV-")
        assert Decimal(response.data["grand_total"]) == Decimal("11.89")
        assert response.data["payload"]["totals"]["subtotal"] == "10.03"
        assert response.data["payload"]["totals"]["tax_total"] == "1.86"
        assert response.data["payload"]["totals"]["round_off"] == "0.00"
        assert response.data["payload"]["totals"]["grand_total"] == "11.89"

    def test_invoice_create_party_id_mode_and_list_filters(
        self, tenant_client, auth
    ) -> None:
        """
        Party-reference issuance resolves tax IDs and supports list filters.
        """
        client = auth(tenant_client)
        issuer = PartyFactory(name="Seller Co", party_type=BillingPartyType.ISSUER)
        PartyTaxIdFactory(party=issuer, scheme="GSTIN", value="29ABCDE1234F1Z5")
        recipient = PartyFactory(name="Buyer Co", party_type=BillingPartyType.RECIPIENT)
        series = DocumentSeriesFactory(doc_type=BillingDocumentType.INVOICE)
        template = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.INVOICE
        )
        payload = _issue_invoice_payload(
            series_id=str(series.pk),
            template_id=str(template.pk),
            issuer={"party_id": str(issuer.pk)},
            recipient={"party_id": str(recipient.pk)},
        )

        create_resp = client.post(
            reverse("billing-invoice-list"), payload, format="json"
        )
        assert create_resp.status_code == 201
        inv_id = create_resp.data["id"]
        assert create_resp.data["payload"]["issuer"]["name"] == "Seller Co"
        assert create_resp.data["payload"]["issuer"]["tax_ids"][0]["scheme"] == "GSTIN"

        list_resp = client.get(
            reverse("billing-invoice-list"),
            {
                "status": "issued",
                "issuer": str(issuer.pk),
                "recipient": str(recipient.pk),
                "number": create_resp.data["number"],
            },
        )
        assert list_resp.status_code == 200
        assert [row["id"] for row in list_resp.data] == [inv_id]

        detail_url = reverse("billing-invoice-detail", kwargs={"pk": inv_id})
        get_resp = client.get(detail_url)
        assert get_resp.status_code == 200
        assert "payload" in get_resp.data
        assert client.put(detail_url, {}, format="json").status_code == 405
        assert client.patch(detail_url, {}, format="json").status_code == 405
        assert client.delete(detail_url).status_code == 405

    @pytest.mark.parametrize("reason", ["inactive", "expired", "wrong_issuer"])
    def test_invoice_rejects_ineligible_tax_rate(
        self, tenant_client, auth, reason: str
    ) -> None:
        """
        Inactive, expired, or wrong-issuer tax rates return HTTP 400.
        """
        client = auth(tenant_client)
        issuer = PartyFactory(party_type=BillingPartyType.ISSUER)
        other_issuer = PartyFactory(party_type=BillingPartyType.ISSUER)
        series = DocumentSeriesFactory(doc_type=BillingDocumentType.INVOICE)
        template = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.INVOICE
        )
        if reason == "inactive":
            tax_rate = TaxRateFactory(is_active=False, valid_from=date(2020, 1, 1))
        elif reason == "expired":
            tax_rate = TaxRateFactory(
                valid_from=date(2020, 1, 1), valid_to=date(2020, 12, 31)
            )
        else:
            tax_rate = TaxRateFactory(issuer=other_issuer, valid_from=date(2020, 1, 1))

        payload = _issue_invoice_payload(
            series_id=str(series.pk),
            template_id=str(template.pk),
            issuer={"party_id": str(issuer.pk)},
            lines=[
                {
                    "description": "Service",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "tax_rate_ids": [str(tax_rate.pk)],
                }
            ],
        )

        response = client.post(reverse("billing-invoice-list"), payload, format="json")

        assert response.status_code == 400

    def test_invoice_idempotency_same_and_conflicting_payload(
        self, tenant_client, auth
    ) -> None:
        """
        Same client id returns 200 on matching payload and 409 on differing payload.
        """
        client = auth(tenant_client)
        series = DocumentSeriesFactory(doc_type=BillingDocumentType.INVOICE)
        template = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.INVOICE
        )
        client_id = str(uuid4())
        payload = _issue_invoice_payload(
            series_id=str(series.pk),
            template_id=str(template.pk),
            client_id=client_id,
        )

        first = client.post(reverse("billing-invoice-list"), payload, format="json")
        assert first.status_code == 201

        retry = client.post(reverse("billing-invoice-list"), payload, format="json")
        assert retry.status_code == 200
        assert retry.data["id"] == client_id
        assert retry.data["number"] == first.data["number"]
        assert Invoice.objects.filter(pk=client_id).count() == 1

        conflict_payload = {
            **payload,
            "lines": [
                {
                    "description": "Different line",
                    "quantity": "2",
                    "unit_price": "50.00",
                    "tax_rate_ids": [],
                }
            ],
        }
        conflict = client.post(
            reverse("billing-invoice-list"), conflict_payload, format="json"
        )
        assert conflict.status_code == 409


@pytest.mark.django_db
class TestReceiptAPI:
    """
    Verify receipt creation, invoice linking, conflicts, filters, and immutability.
    """

    def test_receipt_standalone_and_linked_to_invoice(
        self, tenant_client, auth
    ) -> None:
        """
        Issue a standalone receipt and a receipt linked to an invoice.
        """
        client = auth(tenant_client)
        inv_series = DocumentSeriesFactory(doc_type=BillingDocumentType.INVOICE)
        inv_tpl = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.INVOICE
        )
        rec_series = DocumentSeriesFactory(
            doc_type=BillingDocumentType.RECEIPT, prefix="REC-"
        )
        rec_tpl = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.RECEIPT
        )
        invoice_resp = client.post(
            reverse("billing-invoice-list"),
            _issue_invoice_payload(
                series_id=str(inv_series.pk), template_id=str(inv_tpl.pk)
            ),
            format="json",
        )
        assert invoice_resp.status_code == 201

        standalone = client.post(
            reverse("billing-receipt-list"),
            _issue_receipt_payload(
                series_id=str(rec_series.pk),
                template_id=str(rec_tpl.pk),
                payment_ref="pay_standalone",
            ),
            format="json",
        )
        assert standalone.status_code == 201

        linked = client.post(
            reverse("billing-receipt-list"),
            _issue_receipt_payload(
                series_id=str(rec_series.pk),
                template_id=str(rec_tpl.pk),
                invoice_id=invoice_resp.data["id"],
                payment_ref="pay_linked",
            ),
            format="json",
        )
        assert linked.status_code == 201
        assert linked.data["currency"] == "INR"
        assert (
            linked.data["payload"]["invoice_ref"]["number"]
            == invoice_resp.data["number"]
        )
        assert (
            linked.data["payload"]["issuer"] == invoice_resp.data["payload"]["issuer"]
        )

        list_resp = client.get(
            reverse("billing-receipt-list"),
            {"invoice": invoice_resp.data["id"], "payment_ref": "pay_linked"},
        )
        assert list_resp.status_code == 200
        assert [row["id"] for row in list_resp.data] == [linked.data["id"]]

        detail_url = reverse("billing-receipt-detail", kwargs={"pk": linked.data["id"]})
        assert "payload" in client.get(detail_url).data
        assert client.put(detail_url, {}, format="json").status_code == 405
        assert client.patch(detail_url, {}, format="json").status_code == 405
        assert client.delete(detail_url).status_code == 405

    def test_receipt_duplicate_payment_ref_and_idempotency(
        self, tenant_client, auth
    ) -> None:
        """
        Duplicate payment_ref returns 409; same client id returns 200 or 409.
        """
        client = auth(tenant_client)
        rec_series = DocumentSeriesFactory(
            doc_type=BillingDocumentType.RECEIPT, prefix="REC-"
        )
        rec_tpl = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.RECEIPT
        )
        client_id = str(uuid4())
        payload = _issue_receipt_payload(
            series_id=str(rec_series.pk),
            template_id=str(rec_tpl.pk),
            payment_ref="pay_unique_1",
            client_id=client_id,
        )

        first = client.post(reverse("billing-receipt-list"), payload, format="json")
        assert first.status_code == 201

        retry = client.post(reverse("billing-receipt-list"), payload, format="json")
        assert retry.status_code == 200
        assert Receipt.objects.filter(pk=client_id).count() == 1

        conflict = client.post(
            reverse("billing-receipt-list"),
            {**payload, "amount_paid": "200.00"},
            format="json",
        )
        assert conflict.status_code == 409

        dup_ref = client.post(
            reverse("billing-receipt-list"),
            {**payload, "id": str(uuid4())},
            format="json",
        )
        assert dup_ref.status_code == 200
        assert dup_ref.data["id"] == first.data["id"]

    def test_receipt_rejects_lines_when_invoice_is_linked(
        self, tenant_client, auth
    ) -> None:
        """
        Providing lines alongside a linked invoice returns HTTP 400.
        """
        client = auth(tenant_client)
        invoice = InvoiceFactory()
        rec_series = DocumentSeriesFactory(
            doc_type=BillingDocumentType.RECEIPT, prefix="REC-"
        )
        rec_tpl = InvoiceTemplateFactory(
            interface_type=BillingTemplateInterfaceType.RECEIPT
        )
        payload = _issue_receipt_payload(
            series_id=str(rec_series.pk),
            template_id=str(rec_tpl.pk),
            invoice_id=str(invoice.pk),
            payment_ref="pay_with_lines",
            lines=[
                {
                    "description": "Extra",
                    "quantity": "1",
                    "unit_price": "10.00",
                    "tax_rate_ids": [],
                }
            ],
        )

        response = client.post(reverse("billing-receipt-list"), payload, format="json")

        assert response.status_code == 400


class _DummyExternalStorage(Storage):
    """
    Minimal non-local storage stub returning a signed-style redirect URL.
    """

    def exists(self, name: str) -> bool:
        return True

    def url(self, name: str) -> str:
        return f"https://cdn.example.com/{name}?sig=test"


@pytest.mark.django_db
class TestDocumentPdfAndRerenderAPI:
    """
    Verify shared PDF download and staff-only rerender behavior for invoices and receipts.
    """

    @pytest.mark.parametrize("doc_kind", ["invoice", "receipt"])
    def test_pdf_pending_and_failed_states(
        self, tenant_client, auth, doc_kind: str
    ) -> None:
        """
        Pending returns 202 with Retry-After; failed returns 409 with error code.
        """
        client = auth(tenant_client)
        factory_cls = InvoiceFactory if doc_kind == "invoice" else ReceiptFactory
        pending_doc = factory_cls(render_status=BillingRenderStatus.PENDING)
        failed_doc = factory_cls(
            render_status=BillingRenderStatus.FAILED, render_error="boom"
        )

        pending_resp = client.get(
            reverse(f"billing-{doc_kind}-pdf", kwargs={"pk": pending_doc.pk})
        )
        assert pending_resp.status_code == 202
        assert "Retry-After" in pending_resp.headers

        failed_resp = client.get(
            reverse(f"billing-{doc_kind}-pdf", kwargs={"pk": failed_doc.pk})
        )
        assert failed_resp.status_code == 409
        assert failed_resp.data["code"] == "render_failed"

    @pytest.mark.parametrize("doc_kind", ["invoice", "receipt"])
    def test_pdf_ready_local_file_response(
        self, tenant_client, auth, doc_kind: str
    ) -> None:
        """
        Ready document on local FileSystemStorage streams a PDF FileResponse.
        """
        client = auth(tenant_client)
        factory_cls = InvoiceFactory if doc_kind == "invoice" else ReceiptFactory
        doc = factory_cls(render_status=BillingRenderStatus.READY)
        doc.document.save(f"{doc.pk}.pdf", ContentFile(b"%PDF-1.4 api"), save=False)
        doc.save(update_fields=["document", "render_status", "modified"])

        response = client.get(reverse(f"billing-{doc_kind}-pdf", kwargs={"pk": doc.pk}))

        assert response.status_code == 200
        assert response["Content-Type"] == "application/pdf"
        assert "attachment" in response["Content-Disposition"]
        assert b"".join(response.streaming_content) == b"%PDF-1.4 api"

    @pytest.mark.parametrize("doc_kind", ["invoice", "receipt"])
    def test_pdf_ready_external_storage_redirects_302(
        self, tenant_client, auth, doc_kind: str
    ) -> None:
        """
        Ready document on non-local storage redirects with 302 to storage.url().
        """
        client = auth(tenant_client)
        factory_cls = InvoiceFactory if doc_kind == "invoice" else ReceiptFactory
        doc = factory_cls(render_status=BillingRenderStatus.READY)
        doc.document.name = f"billing/{doc.pk}.pdf"
        doc.save(update_fields=["document", "render_status", "modified"])
        external_storage = _DummyExternalStorage()

        with patch.object(doc.document.field, "storage", external_storage):
            response = client.get(
                reverse(f"billing-{doc_kind}-pdf", kwargs={"pk": doc.pk})
            )

        assert response.status_code == 302
        assert response["Location"].startswith(
            f"https://cdn.example.com/billing/{doc.pk}.pdf"
        )

    @pytest.mark.parametrize("doc_kind", ["invoice", "receipt"])
    def test_pdf_ready_missing_file_requeues_and_returns_202(
        self, tenant_client, auth, run_on_commit, doc_kind: str
    ) -> None:
        """
        Ready document whose stored file is missing re-queues render and returns 202.
        """
        client = auth(tenant_client)
        factory_cls = InvoiceFactory if doc_kind == "invoice" else ReceiptFactory
        doc = factory_cls(render_status=BillingRenderStatus.READY)

        with run_on_commit() as callbacks:
            response = client.get(
                reverse(f"billing-{doc_kind}-pdf", kwargs={"pk": doc.pk})
            )

        assert response.status_code == 202
        assert "Retry-After" in response.headers
        assert len(callbacks) == 1

    @pytest.mark.parametrize("doc_kind", ["invoice", "receipt"])
    def test_rerender_permissions_and_state_guards(
        self, tenant_client, auth, run_on_commit, doc_kind: str
    ) -> None:
        """
        Non-staff gets 403; staff gets 202 on failed/missing and 409 on ready.
        """
        factory_cls = InvoiceFactory if doc_kind == "invoice" else ReceiptFactory
        failed_doc = factory_cls(
            render_status=BillingRenderStatus.FAILED, render_error="err"
        )
        missing_doc = factory_cls(render_status=BillingRenderStatus.READY)
        ready_doc = factory_cls(render_status=BillingRenderStatus.READY)
        ready_doc.document.save(
            f"{ready_doc.pk}.pdf", ContentFile(b"%PDF-1.4 ready"), save=False
        )
        ready_doc.save(update_fields=["document", "render_status", "modified"])

        non_staff = auth(tenant_client, UserFactory(is_staff=False))
        assert (
            non_staff.post(
                reverse(f"billing-{doc_kind}-rerender", kwargs={"pk": failed_doc.pk})
            ).status_code
            == 403
        )

        staff = auth(tenant_client, UserFactory(is_staff=True))
        with run_on_commit() as failed_cbs:
            resp_failed = staff.post(
                reverse(f"billing-{doc_kind}-rerender", kwargs={"pk": failed_doc.pk})
            )
        assert resp_failed.status_code == 202
        assert len(failed_cbs) == 1

        with run_on_commit() as missing_cbs:
            resp_missing = staff.post(
                reverse(f"billing-{doc_kind}-rerender", kwargs={"pk": missing_doc.pk})
            )
        assert resp_missing.status_code == 202
        assert len(missing_cbs) == 1

        with run_on_commit() as ready_cbs:
            resp_ready = staff.post(
                reverse(f"billing-{doc_kind}-rerender", kwargs={"pk": ready_doc.pk})
            )
        assert resp_ready.status_code == 409
        assert ready_cbs == []


@pytest.mark.django_db
class TestBillingOpenAPISchema:
    """
    Ensure drf-spectacular exposes all /api/billing/ paths.
    """

    def test_schema_contains_billing_paths(self) -> None:
        """
        Generated OpenAPI schema includes every top-level billing endpoint group.
        """
        schema = SchemaGenerator().get_schema(public=True)
        paths = schema["paths"]

        expected_prefixes = [
            "/api/billing/parties/",
            "/api/billing/tax-rates/",
            "/api/billing/templates/",
            "/api/billing/series/",
            "/api/billing/invoices/",
            "/api/billing/receipts/",
        ]
        for prefix in expected_prefixes:
            assert any(path.startswith(prefix) for path in paths), prefix
