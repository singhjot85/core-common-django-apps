"""
Private admin registrations for saved billing data and issued documents.
"""

from django.contrib import admin, messages
from django.core.files.base import ContentFile

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_invoice_template_model,
    get_party_model,
    get_party_tax_id_model,
    get_receipt_model,
    get_tax_rate_model,
)
from core.apps.billing.constants import BillingRenderStatus
from core.apps.billing.rendering import BillingRenderError, generate_pdf
from core.libraries.admin_settings.sites import private_admin_site
from core.utils.admin import CoreAdminBase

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
    Manage encrypted identifiers attached to saved parties.
    """

    list_display = ("party", "scheme", "security_key")
    search_fields = ("scheme",)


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

    list_display = ("name", "interface_type", "version", "is_active")

    def get_readonly_fields(self, request, obj=None):
        """
        Lock source fields after a document references this version.
        """
        if obj and (obj.invoices.exists() or obj.receipts.exists()):
            return (*super().get_readonly_fields(request, obj), "template")
        return super().get_readonly_fields(request, obj)


@admin.register(DocumentSeries, site=private_admin_site)
class DocumentSeriesAdmin(CoreAdminBase):
    """
    Inspect independent invoice and receipt counters.
    """

    list_display = ("doc_type", "issuer", "prefix", "suffix", "next_value")


class IssuedDocumentAdmin(CoreAdminBase):
    """
    Allow viewing issued documents and regenerating their stored PDF.
    """

    actions = ("generate_pdf_action",)

    @admin.action(description="Generate PDF")
    def generate_pdf_action(self, request, queryset) -> None:
        """
        Render PDF bytes for each selected invoice or receipt and store them.
        """
        succeeded = 0
        failed = 0
        for doc in queryset.select_related("template"):
            try:
                pdf_bytes = generate_pdf(doc.DOC_TYPE, doc.payload, doc.template)
            except BillingRenderError as exc:
                doc.render_status = BillingRenderStatus.FAILED
                doc.render_error = str(exc)
                doc.save(update_fields=["render_status", "render_error", "modified"])
                failed += 1
                continue

            filename = f"{doc.number or doc.pk}.pdf"
            doc.document.save(filename, ContentFile(pdf_bytes), save=False)
            doc.render_status = BillingRenderStatus.READY
            doc.render_error = ""
            doc.save(
                update_fields=["document", "render_status", "render_error", "modified"]
            )
            succeeded += 1

        if succeeded:
            self.message_user(
                request,
                f"Generated PDF for {succeeded} document(s).",
                level=messages.SUCCESS,
            )
        if failed:
            self.message_user(
                request,
                f"Failed to generate PDF for {failed} document(s). Check render_error.",
                level=messages.ERROR,
            )

    @admin.display(description="Document")
    def document_download_link(self, obj) -> str:
        """
        Link to the permission-gated admin download view instead of raw MEDIA_URL.
        """
        return self.render_file_download_link(obj, "document", label="Download PDF")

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

    list_display = (
        "number",
        "status",
        "issued_at",
        "grand_total",
        "render_status",
        "document_download_link",
    )
    readonly_fields = ("document_download_link",)
    search_fields = ("number",)


@admin.register(Receipt, site=private_admin_site)
class ReceiptAdmin(IssuedDocumentAdmin):
    """
    Inspect receipts.
    """

    list_display = (
        "number",
        "paid_at",
        "amount_paid",
        "payment_ref",
        "render_status",
        "document_download_link",
    )
    readonly_fields = ("document_download_link",)
    search_fields = ("number", "payment_ref")
