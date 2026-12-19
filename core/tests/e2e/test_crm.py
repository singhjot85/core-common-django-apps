"""Exercise customer onboarding and nested resources through tenant APIs."""

import pymupdf
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from core.apps.crm.factories import CustomerPreferenceTypeFactory
from core.apps.crm.interface_types import CRMInterfaceTypeChoices
from core.libraries.swappable_settings.factories import ConfigurationFactory
from core.tests.e2e import steps


@pytest.mark.e2e
@pytest.mark.django_db
class TestCustomerOnboardingFlow:
    """Check a customer and its contacts remain scoped to one tenant."""

    def test_customer_contacts_and_isolation(
        self, tenant_client, other_tenant_client, auth
    ):
        """Create a customer with contacts, then hide it from another tenant."""
        client = auth(tenant_client)
        customer = steps.create_customer(client)
        customer_id = customer["id"]

        phone = steps.create_customer_child(
            client,
            "phones",
            customer_id,
            {"phone": "+14155552671", "phone_type": "personal"},
        )
        email = steps.create_customer_child(
            client,
            "emails",
            customer_id,
            {"email": "ada@example.test", "email_type": "personal"},
        )
        address = steps.create_customer_child(
            client,
            "addresses",
            customer_id,
            {
                "address_type": "current",
                "address_line_1": "12 Example Street",
                "city": "London",
                "postal_code": "10001",
                "country": "GB",
            },
        )
        preference_type = CustomerPreferenceTypeFactory(code="e2e_notifications")
        preference = steps.create_customer_child(
            client,
            "preferences",
            customer_id,
            {"preference_type": str(preference_type.pk), "value": True},
        )
        response = client.post(
            reverse(
                "phones-set-primary",
                kwargs={"customer_pk": customer_id, "pk": phone["id"]},
            )
        )
        assert response.status_code == 200, response.content
        assert response.json()["is_primary"] is True

        detail = steps.get_detail(client, "customer", customer_id)
        assert detail["full_name"] == "Ada Lovelace"
        assert [item["id"] for item in detail["phones"]] == [phone["id"]]
        assert [item["id"] for item in detail["emails"]] == [email["id"]]
        assert [item["id"] for item in detail["addresses"]] == [address["id"]]
        assert [item["id"] for item in detail["preferences"]] == [preference["id"]]

        other = auth(other_tenant_client)
        steps.get_detail(other, "customer", customer_id, expected_status=404)
        steps.get_detail(
            other,
            "phones",
            phone["id"],
            customer_pk=customer_id,
            expected_status=404,
        )

    def test_anonymous_customer_creation_is_denied(self, tenant_client):
        """Anonymous callers cannot create customer records."""
        response = tenant_client.post(
            reverse("customer-list"),
            {"first_name": "Anonymous"},
            format="json",
        )
        assert response.status_code in (401, 403), response.content

    def test_identification_upload_stays_pending_and_isolated(
        self, tenant_client, other_tenant_client, auth
    ):
        """Upload a valid PDF and keep its pending record within one tenant."""
        ConfigurationFactory(
            interface_type=CRMInterfaceTypeChoices.CRM_CONFIGURATION.value,
            details={
                "max_document_upload_size": 10 * 1024 * 1024,
                "ocr_native_text_min_chars": 50,
            },
        )
        client = auth(tenant_client)
        customer = steps.create_customer(client)
        document = pymupdf.open()
        document.new_page()
        pdf_bytes = document.tobytes()
        document.close()
        upload = SimpleUploadedFile(
            "identity.pdf", pdf_bytes, content_type="application/pdf"
        )

        response = client.post(
            reverse("identifications-list", kwargs={"customer_pk": customer["id"]}),
            {"type": "passport", "document": upload},
            format="multipart",
        )
        assert response.status_code == 201, response.content
        identification = response.json()
        assert identification["status"] == "pending"
        assert identification["is_verified"] is False
        assert (
            steps.get_detail(
                client,
                "identifications",
                identification["id"],
                customer_pk=customer["id"],
            )["status"]
            == "pending"
        )

        other = auth(other_tenant_client)
        steps.get_detail(
            other,
            "identifications",
            identification["id"],
            customer_pk=customer["id"],
            expected_status=404,
        )
