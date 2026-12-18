"""
Expose swappable billing model getters and the app settings singleton.
"""

import typing

from django.apps import apps as django_apps
from django.conf import settings

from core.apps.billing.app_settings import BillingSettings

if typing.TYPE_CHECKING:
    from .models_abstract import (
        AbstractBillingDocumentSeries,
        AbstractBillingInvoice,
        AbstractBillingInvoiceTemplate,
        AbstractBillingParty,
        AbstractBillingPartyTaxId,
        AbstractBillingReceipt,
        AbstractBillingTaxRate,
    )


app_settings: BillingSettings = BillingSettings()


def get_party_model():
    """
    Return the configured Party model.
    """
    return typing.cast(
        type["AbstractBillingParty"],
        django_apps.get_model(settings.BILLING_PARTY_MODEL, require_ready=False),
    )


def get_party_tax_id_model():
    """
    Return the configured PartyTaxId model.
    """
    return typing.cast(
        type["AbstractBillingPartyTaxId"],
        django_apps.get_model(settings.BILLING_PARTY_TAX_ID_MODEL, require_ready=False),
    )


def get_tax_rate_model():
    """
    Return the configured TaxRate model.
    """
    return typing.cast(
        type["AbstractBillingTaxRate"],
        django_apps.get_model(settings.BILLING_TAX_RATE_MODEL, require_ready=False),
    )


def get_invoice_template_model():
    """
    Return the configured InvoiceTemplate model.
    """
    return typing.cast(
        type["AbstractBillingInvoiceTemplate"],
        django_apps.get_model(
            settings.BILLING_INVOICE_TEMPLATE_MODEL, require_ready=False
        ),
    )


def get_document_series_model():
    """
    Return the configured DocumentSeries model.
    """
    return typing.cast(
        type["AbstractBillingDocumentSeries"],
        django_apps.get_model(
            settings.BILLING_DOCUMENT_SERIES_MODEL, require_ready=False
        ),
    )


def get_invoice_model():
    """
    Return the configured Invoice model.
    """
    return typing.cast(
        type["AbstractBillingInvoice"],
        django_apps.get_model(settings.BILLING_INVOICE_MODEL, require_ready=False),
    )


def get_receipt_model():
    """
    Return the configured Receipt model.
    """
    return typing.cast(
        type["AbstractBillingReceipt"],
        django_apps.get_model(settings.BILLING_RECEIPT_MODEL, require_ready=False),
    )
