"""
Billing model constraints, numbering, and immutable issue snapshots.
"""

import uuid
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from django_tenants.utils import schema_context

from core.apps.billing.factories import (
    DocumentSeriesFactory,
    InvoiceFactory,
    InvoiceTemplateFactory,
    PartyFactory,
    PartyTaxIdFactory,
    ReceiptFactory,
    TaxRateFactory,
)


@pytest.mark.django_db
class TestBillingModels:
    """
    Exercise the billing database rules in a tenant schema.
    """

    def test_party_tax_scheme_is_unique_per_party(self):
        """
        Reject a duplicate tax scheme for one party.
        """
        tax_id = PartyTaxIdFactory(scheme="GSTIN")

        with pytest.raises(IntegrityError), transaction.atomic():
            PartyTaxIdFactory(party=tax_id.party, scheme="GSTIN")

    def test_party_tax_scheme_rejects_unknown_choice(self):
        """
        Reject a tax identity whose scheme is not in the billing choices.
        """
        tax_id = PartyTaxIdFactory(scheme="GSTIN")
        tax_id.scheme = "UNKNOWN"

        with pytest.raises(ValidationError) as error:
            tax_id.full_clean()

        assert "scheme" in error.value.message_dict

    def test_tax_rate_change_requires_new_row(self):
        """
        Reject changing a saved bracket's rate in place.
        """
        rate = TaxRateFactory()
        rate.rate = Decimal("19.0000")

        with pytest.raises(ValidationError, match="new tax rate"):
            rate.save()

    def test_tax_rate_can_be_end_dated(self):
        """
        Allow ending a bracket without changing its original rate.
        """
        rate = TaxRateFactory()
        rate.valid_to = rate.valid_from
        rate.save(update_fields=["valid_to"])

        rate.refresh_from_db()
        assert rate.valid_to == rate.valid_from

    def test_template_source_is_frozen_after_use(self):
        """
        Reject a source edit after an invoice uses a template.
        """
        invoice = InvoiceFactory()
        template = invoice.template
        template.template = "<p>changed</p>"

        with pytest.raises(ValidationError, match="used template"):
            template.full_clean()

    def test_template_source_can_change_before_use(self):
        """
        Allow editing a template that has no document references.
        """
        template = InvoiceTemplateFactory()
        template.template = "<p>{{ number }}</p>"
        template.full_clean()
        template.save(update_fields=["template"])

        template.refresh_from_db()
        assert template.template == "<p>{{ number }}</p>"

    def test_used_template_can_be_deactivated(self):
        """
        Allow disabling a referenced version while keeping its source fixed.
        """
        template = InvoiceFactory().template
        template.is_active = False
        template.full_clean()
        template.save(update_fields=["is_active"])

        template.refresh_from_db()
        assert template.is_active is False

    def test_issue_allocates_separate_invoice_and_receipt_numbers(self):
        """
        Number invoice and receipt series independently.
        """
        invoice_series = DocumentSeriesFactory(prefix="INV-")
        receipt_series = DocumentSeriesFactory(doc_type="receipt", prefix="REC-")

        invoices = [InvoiceFactory(series=invoice_series) for _ in range(2)]
        receipt = ReceiptFactory(series=receipt_series)

        assert [item.number for item in invoices] == ["INV-1", "INV-2"]
        assert receipt.number == "REC-1"
        invoice_series.refresh_from_db()
        receipt_series.refresh_from_db()
        assert (invoice_series.next_value, receipt_series.next_value) == (3, 2)

    def test_wrong_series_type_rejected_without_advancing_counter(self):
        """
        Reject an invoice against a receipt series without consuming a number.
        """
        series = DocumentSeriesFactory(doc_type="receipt")
        invoice = InvoiceFactory.build(series=series)

        with pytest.raises(ValidationError, match="series types"):
            invoice.clean()

        series.refresh_from_db()
        assert series.next_value == 1

    def test_issued_invoice_rejects_payload_edit(self):
        """
        Keep the issued invoice snapshot immutable.
        """
        invoice = InvoiceFactory()
        invoice.payload = {"schema_version": 2}

        with pytest.raises(ValidationError, match="immutable"):
            invoice.full_clean()

    def test_issued_invoice_rejects_total_edit(self):
        """
        Keep the reportable total fixed after issue.
        """
        invoice = InvoiceFactory()
        invoice.grand_total = Decimal("200.0000")

        with pytest.raises(ValidationError, match="immutable"):
            invoice.full_clean()

    def test_issued_invoice_allows_render_state_update(self):
        """
        Persist a render result without changing frozen invoice fields.
        """
        invoice = InvoiceFactory()
        invoice.render_status = "ready"
        invoice.full_clean()
        invoice.save(update_fields=["render_status"])

        invoice.refresh_from_db()
        assert invoice.render_status == "ready"

    def test_issuing_existing_row_persists_allocated_number(self):
        """
        Persist the allocated number when issue uses update_fields.
        """
        invoice = InvoiceFactory(issued_at=None)
        invoice.issued_at = timezone.now()
        invoice.save(update_fields=["issued_at"])

        invoice.refresh_from_db()
        assert invoice.number == "INV-1"

    def test_receipt_payment_reference_is_unique(self):
        """
        Reject a repeated gateway transaction reference.
        """
        ReceiptFactory(payment_ref="same-transaction")

        with pytest.raises(IntegrityError), transaction.atomic():
            ReceiptFactory(payment_ref="same-transaction")

    def test_issued_receipt_rejects_payment_edit(self):
        """
        Keep payment evidence fixed after receipt issue.
        """
        receipt = ReceiptFactory()
        receipt.amount_paid = Decimal("200.0000")

        with pytest.raises(ValidationError, match="immutable"):
            receipt.full_clean()

    def test_parties_are_isolated_by_tenant_schema(self, second_tenant):
        """
        Keep a saved party invisible in a different tenant schema.
        """
        party = PartyFactory()

        with schema_context(second_tenant.schema_name):
            assert not type(party).objects.filter(pk=party.pk).exists()

    def test_invoice_uuid_can_be_client_supplied(self):
        """
        Keep a caller-supplied UUID for an issued invoice.
        """
        document_id = uuid.uuid5(uuid.NAMESPACE_URL, "billing/usage/123")
        invoice = InvoiceFactory(id=document_id)

        assert invoice.pk == document_id
