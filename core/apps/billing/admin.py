"""
Private admin registrations for saved billing data and issued documents.
"""

from django.contrib import admin

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_invoice_template_model,
    get_party_model,
    get_party_tax_id_model,
    get_receipt_model,
    get_tax_rate_model,
)
from core.libraries.admin_settings.utils import CoreAdminBase
from core.utils.admin import private_admin_site

Party = get_party_model()
PartyTaxId = get_party_tax_id_model()
TaxRate = get_tax_rate_model()
InvoiceTemplate = get_invoice_template_model()
DocumentSeries = get_document_series_model()
Invoice = get_invoice_model()
Receipt = get_receipt_model()


@admin.register(Party, site=private_admin_site)
class PartyAdmin(CoreAdminBase):
    """
    Manage saved party suggestions.
    """

    list_display = ("name", "party_type", "email")
    search_fields = ("name", "legal_name", "email")


@admin.register(PartyTaxId, site=private_admin_site)
class PartyTaxIdAdmin(CoreAdminBase):
    """
    Manage identifiers attached to saved parties.
    """

    list_display = ("party", "scheme", "value")
    search_fields = ("scheme", "value")


@admin.register(TaxRate, site=private_admin_site)
class TaxRateAdmin(CoreAdminBase):
    """
    Inspect effective tax rates.
    """

    list_display = ("name", "tax_type", "rate", "country", "valid_from", "valid_to")


@admin.register(InvoiceTemplate, site=private_admin_site)
class InvoiceTemplateAdmin(CoreAdminBase):
    """
    Manage unused template versions and inspect used ones.
    """

    list_display = ("name", "doc_type", "version", "is_active")

    def get_readonly_fields(self, request, obj=None):
        """
        Lock source fields after a document references this version.
        """
        if obj and (obj.invoices.exists() or obj.receipts.exists()):
            return (*super().get_readonly_fields(request, obj), "html", "css")
        return super().get_readonly_fields(request, obj)


@admin.register(DocumentSeries, site=private_admin_site)
class DocumentSeriesAdmin(CoreAdminBase):
    """
    Inspect independent invoice and receipt counters.
    """

    list_display = ("doc_type", "issuer", "prefix", "suffix", "next_value")


class IssuedDocumentAdmin(CoreAdminBase):
    """
    Allow viewing issued documents without editing their frozen content.
    """

    def has_change_permission(self, request, obj=None):
        """
        Prevent editing an issued document through the admin.
        """
        return super().has_change_permission(request, obj) and (
            obj is None or obj.issued_at is None
        )

    def has_delete_permission(self, request, obj=None):
        """
        Prevent deleting an issued document through the admin.
        """
        return False

    def has_add_permission(self, request):
        """
        Leave document creation to the issuance workflow.
        """
        return False


@admin.register(Invoice, site=private_admin_site)
class InvoiceAdmin(IssuedDocumentAdmin):
    """
    Inspect invoices.
    """

    list_display = ("number", "status", "issued_at", "grand_total", "render_status")
    search_fields = ("number",)


@admin.register(Receipt, site=private_admin_site)
class ReceiptAdmin(IssuedDocumentAdmin):
    """
    Inspect receipts.
    """

    list_display = ("number", "paid_at", "amount_paid", "payment_ref", "render_status")
    search_fields = ("number", "payment_ref")
