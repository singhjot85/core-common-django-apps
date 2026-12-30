"""
Factories for tenant billing model tests.
"""

from datetime import date
from decimal import Decimal

import factory
from django.utils import timezone

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_invoice_template_model,
    get_party_model,
    get_party_tax_id_model,
    get_receipt_model,
    get_tax_rate_model,
)

Party = get_party_model()
PartyTaxId = get_party_tax_id_model()
TaxRate = get_tax_rate_model()
InvoiceTemplate = get_invoice_template_model()
DocumentSeries = get_document_series_model()
Invoice = get_invoice_model()
Receipt = get_receipt_model()


class PartyFactory(factory.django.DjangoModelFactory):
    """
    Create a reusable billing party.
    """

    class Meta:
        model = Party

    name = factory.Sequence(lambda n: f"Party {n}")
    address = {"line1": "1 Main Street", "country": "IN"}


class PartyTaxIdFactory(factory.django.DjangoModelFactory):
    """
    Create a tax identifier for a saved party.
    """

    class Meta:
        model = PartyTaxId

    party = factory.SubFactory(PartyFactory)
    scheme = "GSTIN"
    value = factory.Sequence(lambda n: f"VALUE{n}")


class TaxRateFactory(factory.django.DjangoModelFactory):
    """
    Create a dated tax rate.
    """

    class Meta:
        model = TaxRate

    name = "GST 18%"
    tax_type = "GST"
    rate = Decimal("18.0000")
    country = "IN"
    valid_from = date(2026, 1, 1)


class InvoiceTemplateFactory(factory.django.DjangoModelFactory):
    """
    Create an unused invoice, receipt, or base template version.
    """

    class Meta:
        model = InvoiceTemplate

    name = factory.Sequence(lambda n: f"Template {n}")
    interface_type = "invoice"
    version = "1.0.0"
    template = "<p>{{ number }}</p>"


class DocumentSeriesFactory(factory.django.DjangoModelFactory):
    """
    Create an independent document number series.
    """

    class Meta:
        model = DocumentSeries

    doc_type = "invoice"
    prefix = "INV-"


class InvoiceFactory(factory.django.DjangoModelFactory):
    """
    Create an issued invoice with a locked series number.
    """

    class Meta:
        model = Invoice

    series = factory.SubFactory(DocumentSeriesFactory)
    template = factory.SubFactory(InvoiceTemplateFactory)
    currency = "INR"
    payload = {"schema_version": 1}
    issued_at = factory.LazyFunction(timezone.now)
    grand_total = Decimal("100.0000")


class ReceiptFactory(factory.django.DjangoModelFactory):
    """
    Create an issued receipt with its own number series.
    """

    class Meta:
        model = Receipt

    series = factory.SubFactory(
        DocumentSeriesFactory, doc_type="receipt", prefix="REC-"
    )
    template = factory.SubFactory(InvoiceTemplateFactory, interface_type="receipt")
    currency = "INR"
    payload = {"schema_version": 1}
    issued_at = factory.LazyFunction(timezone.now)
    amount_paid = Decimal("100.0000")
    payment_ref = factory.Sequence(lambda n: f"gateway-{n}")
    paid_at = factory.LazyFunction(timezone.now)
