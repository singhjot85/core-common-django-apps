"""
Default swappable billing models for tenant schemas.
"""

from core.apps.billing import models_abstract


class Party(models_abstract.AbstractBillingParty):
    """
    Store a tenant's reusable issuer or recipient profile.
    """

    class Meta(models_abstract.AbstractBillingParty.Meta):
        swappable = "BILLING_PARTY_MODEL"


class PartyTaxId(models_abstract.AbstractBillingPartyTaxId):
    """
    Store one tax identity for a saved billing party.
    """

    class Meta(models_abstract.AbstractBillingPartyTaxId.Meta):
        swappable = "BILLING_PARTY_TAX_ID_MODEL"


class TaxRate(models_abstract.AbstractBillingTaxRate):
    """
    Store an effective-dated tax percentage for later calculation.
    """

    class Meta(models_abstract.AbstractBillingTaxRate.Meta):
        swappable = "BILLING_TAX_RATE_MODEL"


class InvoiceTemplate(models_abstract.AbstractBillingInvoiceTemplate):
    """
    Store a versioned HTML and CSS document template.
    """

    class Meta(models_abstract.AbstractBillingInvoiceTemplate.Meta):
        swappable = "BILLING_INVOICE_TEMPLATE_MODEL"


class DocumentSeries(models_abstract.AbstractBillingDocumentSeries):
    """
    Allocate document numbers for one type and issuer.
    """

    class Meta(models_abstract.AbstractBillingDocumentSeries.Meta):
        swappable = "BILLING_DOCUMENT_SERIES_MODEL"


class Invoice(models_abstract.AbstractBillingInvoice):
    """
    Store an invoice's issue snapshot and reportable total.
    """

    class Meta(models_abstract.AbstractBillingInvoice.Meta):
        swappable = "BILLING_INVOICE_MODEL"


class Receipt(models_abstract.AbstractBillingReceipt):
    """
    Store evidence of a payment, with an optional invoice link.
    """

    class Meta(models_abstract.AbstractBillingReceipt.Meta):
        swappable = "BILLING_RECEIPT_MODEL"
