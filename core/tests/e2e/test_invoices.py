"""Exercise invoice creation, calculated totals, and tenant isolation over HTTP."""

import pytest
from django.urls import reverse

from core.tests.e2e import steps


@pytest.fixture(autouse=True)
def invoice_urlconf(settings):
    """Mount invoice routes for this host-level API flow."""
    settings.ROOT_URLCONF = "core.tests.e2e.urls"


@pytest.mark.e2e
@pytest.mark.django_db
class TestInvoiceFlow:
    """Cover the invoice API as a host would mount it."""

    def test_invoice_items_fees_totals_and_isolation(
        self, tenant_client, other_tenant_client, auth
    ):
        """Build an invoice through API steps and isolate its totals by tenant."""
        client = auth(tenant_client)
        org = steps.create_invoice_resource(
            client, "billing-organization", {"organization_name": "Example Billing"}
        )
        party = steps.create_invoice_resource(
            client, "invoice-party", {"first_name": "Ada", "last_name": "Lovelace"}
        )
        address = steps.create_invoice_resource(
            client,
            "invoice-address",
            {
                "address_line_1": "12 Example Street",
                "city": "London",
                "postal_code": "10001",
                "country": "GB",
            },
        )
        item = steps.create_invoice_resource(
            client, "invoice-item", {"name": "Ride", "price": "12.50"}
        )
        invoice = steps.create_invoice_resource(
            client,
            "invoice",
            {
                "biller": org["id"],
                "party": party["id"],
                "billing_address": address["id"],
            },
        )
        assert invoice["invoice_number"]
        assert invoice["shipping_address"] == address["id"]

        entry = steps.create_invoice_resource(
            client,
            "invoice-item-entry",
            {
                "invoice": invoice["id"],
                "item": item["id"],
                "item_name": "Ride",
                "price": "12.50",
                "quantity": "2.00",
            },
        )
        fee = steps.create_invoice_resource(
            client,
            "invoice-item-fee",
            {"item_entry": entry["id"], "rate": "10.00", "description": "Tax"},
        )

        detail = steps.get_detail(client, "invoice", invoice["id"])
        assert detail["subtotal"] == "25.00"
        assert detail["total_fees"] == "2.50"
        assert detail["grand_total"] == "27.50"
        assert detail["item_entries"][0]["fees"][0]["id"] == fee["id"]

        delete_response = client.delete(
            reverse("invoice-detail", kwargs={"pk": invoice["id"]})
        )
        assert delete_response.status_code == 405, delete_response.content

        other = auth(other_tenant_client)
        steps.get_detail(other, "invoice", invoice["id"], expected_status=404)

    def test_customer_can_be_snapshotted_as_invoice_party(
        self, tenant_client, other_tenant_client, auth
    ):
        """Link a CRM customer to an invoice party and hide both in another tenant."""
        client = auth(tenant_client)
        customer = steps.create_customer(client)
        party = steps.create_invoice_resource(
            client,
            "invoice-party",
            {
                "customer": customer["id"],
                "first_name": customer["first_name"],
                "last_name": customer["last_name"],
            },
        )
        assert party["customer"] == customer["id"]
        assert (
            steps.get_detail(client, "invoice-party", party["id"])["customer"]
            == customer["id"]
        )

        other = auth(other_tenant_client)
        steps.get_detail(other, "customer", customer["id"], expected_status=404)
        steps.get_detail(other, "invoice-party", party["id"], expected_status=404)
