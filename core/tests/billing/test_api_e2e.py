"""
End-to-end API flow tests for billing endpoints and tenant isolation.
"""

from decimal import Decimal

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse
from django_tenants.utils import schema_context

from core.apps.billing import get_invoice_model
from core.apps.billing.constants import (
    BillingDocumentType,
    BillingPartyType,
    BillingRenderStatus,
    BillingTemplateInterfaceType,
)
from core.apps.users.factories import UserFactory
from core.tests.conftest import other_tenant_schema_name

Invoice = get_invoice_model()


@pytest.mark.e2e
@pytest.mark.django_db
class TestBillingAPIE2EFlows:
    """
    Black-box HTTP flows across billing resources, PDF lifecycle, and tenancy.
    """

    def test_full_invoice_lifecycle_flow(
        self, tenant_client, auth, django_capture_on_commit_callbacks
    ) -> None:
        """
        Create party, tax rate, template, and series, issue invoice, retry, and download PDF.
        """
        client = auth(tenant_client)

        issuer = client.post(
            reverse("billing-party-list"),
            {
                "party_type": BillingPartyType.ISSUER,
                "name": "Acme SaaS",
                "address": {"line1": "1 Cloud Way", "country": "IN"},
            },
            format="json",
        )
        assert issuer.status_code == 201
        recipient = client.post(
            reverse("billing-party-list"),
            {
                "party_type": BillingPartyType.RECIPIENT,
                "name": "Beta Client",
                "address": {"line1": "2 Client Rd", "country": "IN"},
            },
            format="json",
        )
        assert recipient.status_code == 201

        tax_rate = client.post(
            reverse("billing-tax-rate-list"),
            {
                "issuer": issuer.data["id"],
                "name": "GST 18%",
                "tax_type": "GST",
                "rate": "18.0000",
                "country": "IN",
                "valid_from": "2020-01-01",
                "is_active": True,
            },
            format="json",
        )
        assert tax_rate.status_code == 201

        template = client.post(
            reverse("billing-template-list"),
            {
                "name": "E2E Invoice",
                "interface_type": BillingTemplateInterfaceType.INVOICE,
                "version": "1.0.0",
                "template": "<html><body><h1>{{ number }}</h1></body></html>",
                "is_active": True,
            },
            format="json",
        )
        assert template.status_code == 201

        series = client.post(
            reverse("billing-series-list"),
            {
                "doc_type": BillingDocumentType.INVOICE,
                "issuer": issuer.data["id"],
                "prefix": "E2E-INV-",
            },
            format="json",
        )
        assert series.status_code == 201

        invoice_payload = {
            "id": "11111111-1111-1111-1111-111111111111",
            "series": series.data["id"],
            "template": template.data["id"],
            "issuer": {"party_id": issuer.data["id"]},
            "recipient": {"party_id": recipient.data["id"]},
            "currency": "INR",
            "lines": [
                {
                    "description": "Annual Subscription",
                    "quantity": "1",
                    "unit_price": "1000.00",
                    "tax_rate_ids": [tax_rate.data["id"]],
                }
            ],
        }
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            created = client.post(
                reverse("billing-invoice-list"), invoice_payload, format="json"
            )
        assert created.status_code == 201
        assert len(callbacks) == 1
        assert created.data["number"].startswith("E2E-INV-")
        assert Decimal(created.data["grand_total"]) == Decimal("1180.00")

        retry = client.post(
            reverse("billing-invoice-list"), invoice_payload, format="json"
        )
        assert retry.status_code == 200
        assert retry.data["number"] == created.data["number"]

        pdf_url = reverse("billing-invoice-pdf", kwargs={"pk": created.data["id"]})
        pending = client.get(pdf_url)
        assert pending.status_code == 202
        assert "Retry-After" in pending.headers

        inv = Invoice.objects.get(pk=created.data["id"])
        inv.render_status = BillingRenderStatus.READY
        inv.document.save(f"{inv.pk}.pdf", ContentFile(b"%PDF-1.4 e2e"), save=False)
        inv.save(update_fields=["render_status", "document", "modified"])

        ready = client.get(pdf_url)
        assert ready.status_code == 200
        assert b"".join(ready.streaming_content) == b"%PDF-1.4 e2e"

        inv.document.storage.delete(inv.document.name)
        with django_capture_on_commit_callbacks(execute=False) as requeue_cbs:
            missing = client.get(pdf_url)
        assert missing.status_code == 202
        assert len(requeue_cbs) == 1

    def test_full_receipt_linked_to_invoice_flow(
        self, tenant_client, auth, django_capture_on_commit_callbacks
    ) -> None:
        """
        Issue a receipt linked to an invoice, verify auto-filled refs, duplicate 409, and rerender.
        """
        client = auth(tenant_client, UserFactory(is_staff=True))

        inv_series = client.post(
            reverse("billing-series-list"),
            {"doc_type": BillingDocumentType.INVOICE, "prefix": "REC-INV-"},
            format="json",
        )
        rec_series = client.post(
            reverse("billing-series-list"),
            {"doc_type": BillingDocumentType.RECEIPT, "prefix": "E2E-REC-"},
            format="json",
        )
        inv_tpl = client.post(
            reverse("billing-template-list"),
            {
                "name": "Inv Base",
                "interface_type": BillingTemplateInterfaceType.INVOICE,
                "version": "1.0.0",
                "template": "<p>{{ number }}</p>",
            },
            format="json",
        )
        rec_tpl = client.post(
            reverse("billing-template-list"),
            {
                "name": "Rec Base",
                "interface_type": BillingTemplateInterfaceType.RECEIPT,
                "version": "1.0.0",
                "template": "<p>{{ number }}</p>",
            },
            format="json",
        )
        invoice = client.post(
            reverse("billing-invoice-list"),
            {
                "series": inv_series.data["id"],
                "template": inv_tpl.data["id"],
                "issuer": {
                    "name": "Seller",
                    "address": {"line1": "1 St", "country": "IN"},
                },
                "recipient": {
                    "name": "Buyer",
                    "address": {"line1": "2 St", "country": "IN"},
                },
                "currency": "INR",
                "lines": [
                    {
                        "description": "Plan",
                        "quantity": "1",
                        "unit_price": "500.00",
                        "tax_rate_ids": [],
                    }
                ],
            },
            format="json",
        )
        assert invoice.status_code == 201

        receipt_payload = {
            "series": rec_series.data["id"],
            "template": rec_tpl.data["id"],
            "invoice": invoice.data["id"],
            "amount_paid": "500.00",
            "payment_ref": "e2e_pay_001",
            "paid_at": "2026-06-15T12:00:00Z",
        }
        receipt = client.post(
            reverse("billing-receipt-list"), receipt_payload, format="json"
        )
        assert receipt.status_code == 201
        assert (
            receipt.data["payload"]["invoice_ref"]["number"] == invoice.data["number"]
        )
        assert receipt.data["currency"] == "INR"

        dup = client.post(
            reverse("billing-receipt-list"), receipt_payload, format="json"
        )
        assert dup.status_code == 200
        assert dup.data["id"] == receipt.data["id"]

        pdf_url = reverse("billing-receipt-pdf", kwargs={"pk": receipt.data["id"]})
        assert client.get(pdf_url).status_code == 202

        rerender_url = reverse(
            "billing-receipt-rerender", kwargs={"pk": receipt.data["id"]}
        )
        with django_capture_on_commit_callbacks(execute=False) as rerender_cbs:
            rerender_resp = client.post(rerender_url)
        assert rerender_resp.status_code == 202
        assert len(rerender_cbs) == 1

    def test_tenant_isolation_hides_objects_and_pdfs(
        self, tenant_client, other_tenant_client, auth
    ) -> None:
        """
        Objects created in tenant A are invisible and not downloadable from tenant B.
        """
        client_a = auth(tenant_client)
        party_a = client_a.post(
            reverse("billing-party-list"),
            {
                "party_type": BillingPartyType.ISSUER,
                "name": "Tenant A Only",
                "address": {"line1": "1 A St", "country": "IN"},
            },
            format="json",
        )
        assert party_a.status_code == 201

        series_a = client_a.post(
            reverse("billing-series-list"),
            {"doc_type": BillingDocumentType.INVOICE, "prefix": "A-"},
            format="json",
        )
        tpl_a = client_a.post(
            reverse("billing-template-list"),
            {
                "name": "Tenant A Tpl",
                "interface_type": BillingTemplateInterfaceType.INVOICE,
                "version": "1.0.0",
                "template": "<p>{{ number }}</p>",
            },
            format="json",
        )
        inv_a = client_a.post(
            reverse("billing-invoice-list"),
            {
                "series": series_a.data["id"],
                "template": tpl_a.data["id"],
                "issuer": {"party_id": party_a.data["id"]},
                "recipient": {
                    "name": "Buyer A",
                    "address": {"line1": "2 A St", "country": "IN"},
                },
                "currency": "INR",
                "lines": [
                    {
                        "description": "Work",
                        "quantity": "1",
                        "unit_price": "100.00",
                        "tax_rate_ids": [],
                    }
                ],
            },
            format="json",
        )
        assert inv_a.status_code == 201

        with schema_context(other_tenant_schema_name):
            user_b = UserFactory()
        client_b = auth(other_tenant_client, user_b)

        assert client_b.get(reverse("billing-party-list")).data == []
        assert (
            client_b.get(
                reverse("billing-party-detail", kwargs={"pk": party_a.data["id"]})
            ).status_code
            == 404
        )
        assert client_b.get(reverse("billing-invoice-list")).data == []
        assert (
            client_b.get(
                reverse("billing-invoice-detail", kwargs={"pk": inv_a.data["id"]})
            ).status_code
            == 404
        )
        assert (
            client_b.get(
                reverse("billing-invoice-pdf", kwargs={"pk": inv_a.data["id"]})
            ).status_code
            == 404
        )
