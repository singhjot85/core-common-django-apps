"""
Tests for FileDownloadAdminMixin and CanDownloadDocumentPermission.
"""

from pathlib import Path

import pytest
from django.contrib.auth.models import Permission
from django.core.files.base import ContentFile
from django.urls import reverse

from core.apps.billing.factories import InvoiceFactory, ReceiptFactory
from core.apps.users.factories import UserFactory


def _download_url(model_name: str, obj_pk: object, field_name: str = "document") -> str:
    """
    Build the private admin file-download URL for a billing document.
    """
    return reverse(
        f"private_admin:billing_{model_name}_download_file",
        kwargs={"object_id": obj_pk, "field_name": field_name},
    )


@pytest.mark.django_db
class TestFileDownloadAdminMixin:
    """
    Verify permission-gated FileField downloads across Invoice and Receipt admins.
    """

    def test_superuser_can_download_pdf_without_media_serving(
        self, tenant_client
    ) -> None:
        """
        Stream attached PDF bytes via FileResponse for an authorized superuser.
        """
        invoice = InvoiceFactory()
        invoice.document.save("INV-1.pdf", ContentFile(b"%PDF-1.4 test"), save=False)
        invoice.save(update_fields=["document", "modified"])

        admin_user = UserFactory(is_staff=True, is_superuser=True)
        tenant_client.force_login(admin_user)

        response = tenant_client.get(_download_url("invoice", invoice.pk))
        assert response.status_code == 200
        assert "attachment" in response["Content-Disposition"]
        assert Path(invoice.document.name).name in response["Content-Disposition"]
        assert b"".join(response.streaming_content) == b"%PDF-1.4 test"

    def test_staff_with_can_download_document_perm_can_download(
        self, tenant_client
    ) -> None:
        """
        Allow non-superuser staff holding billing.can_download_document.
        """
        receipt = ReceiptFactory()
        receipt.document.save("REC-1.pdf", ContentFile(b"%PDF-1.4 rec"), save=False)
        receipt.save(update_fields=["document", "modified"])

        staff = UserFactory(is_staff=True, is_superuser=False)
        perm = Permission.objects.get(
            content_type__app_label="billing",
            codename="can_download_document",
        )
        staff.user_permissions.add(perm)
        tenant_client.force_login(staff)

        response = tenant_client.get(_download_url("receipt", receipt.pk))
        assert response.status_code == 200
        assert b"".join(response.streaming_content) == b"%PDF-1.4 rec"

    def test_staff_without_permission_gets_403(self, tenant_client) -> None:
        """
        Reject staff users who do not hold billing.can_download_document.
        """
        invoice = InvoiceFactory()
        invoice.document.save("INV-2.pdf", ContentFile(b"%PDF-1.4 secret"), save=False)
        invoice.save(update_fields=["document", "modified"])

        staff = UserFactory(is_staff=True, is_superuser=False)
        tenant_client.force_login(staff)

        response = tenant_client.get(_download_url("invoice", invoice.pk))
        assert response.status_code == 403

    def test_invalid_field_name_returns_404(self, tenant_client) -> None:
        """
        Reject download attempts targeting non-FileField attributes.
        """
        invoice = InvoiceFactory()
        admin_user = UserFactory(is_staff=True, is_superuser=True)
        tenant_client.force_login(admin_user)

        response = tenant_client.get(
            _download_url("invoice", invoice.pk, field_name="number")
        )
        assert response.status_code == 404

    def test_empty_file_field_returns_404(self, tenant_client) -> None:
        """
        Return 404 when the record has no stored file attached.
        """
        invoice = InvoiceFactory()
        admin_user = UserFactory(is_staff=True, is_superuser=True)
        tenant_client.force_login(admin_user)

        response = tenant_client.get(_download_url("invoice", invoice.pk))
        assert response.status_code == 404
