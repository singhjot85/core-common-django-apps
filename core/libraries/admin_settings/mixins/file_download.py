"""
Reusable Django Admin mixin for permission-gated FileField downloads.
"""

from pathlib import Path
from typing import TYPE_CHECKING, Any

from django.contrib.admin.utils import unquote
from django.core.exceptions import PermissionDenied
from django.db import models
from django.http import FileResponse, Http404, HttpRequest
from django.urls import path, reverse
from django.utils.html import format_html

from core.libraries.admin_settings.permissions import CanDownloadDocumentPermission

if TYPE_CHECKING:
    from django.urls import URLPattern


def get_file_fields(model: type[models.Model]) -> list[models.FileField]:
    """
    Return all concrete ``FileField`` definitions declared on ``model``.
    """
    return [
        field
        for field in model._meta.get_fields()
        if isinstance(field, models.FileField) and field.concrete
    ]


class FileDownloadAdminMixin:
    """
    Mount a permission-gated download endpoint for every ``FileField`` on a model.

    Models without any ``FileField`` incur no URL or rendering overhead.
    Downloads stream through ``FileResponse`` so private media stays behind
    Django permissions even when ``SERVE_MEDIA_IN_DEBUG`` is False.
    """

    opts: Any
    admin_site: Any
    model: type[models.Model]
    download_permission_class: type[CanDownloadDocumentPermission] = (
        CanDownloadDocumentPermission
    )

    def has_download_document_permission(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
        *,
        field_name: str | None = None,
    ) -> bool:
        """
        Check ``download_permission_class`` for downloading a document field.
        """
        checker = self.download_permission_class()
        return checker.has_permission(
            request,
            obj=obj,
            app_label=self.opts.app_label,
            field_name=field_name,
        )

    def get_urls(self) -> list["URLPattern"]:
        """
        Mount ``<object_id>/download/<field_name>/`` when the model has FileFields.
        """
        if not get_file_fields(self.model):
            return super().get_urls()  # type: ignore[misc]  # Django mixin

        info = (self.opts.app_label, self.opts.model_name)
        custom_urls = [
            path(
                "<path:object_id>/download/<str:field_name>/",
                self.admin_site.admin_view(self.download_file_view),
                name="%s_%s_download_file" % info,
            ),
        ]
        return custom_urls + super().get_urls()  # type: ignore[misc]  # Django mixin

    def download_file_view(
        self,
        request: HttpRequest,
        object_id: str,
        field_name: str,
    ) -> FileResponse:
        """
        Stream the requested ``FileField`` as an attachment after checking permission.
        """
        allowed_names = {field.name for field in get_file_fields(self.model)}
        if field_name not in allowed_names:
            raise Http404(f"No downloadable file field named '{field_name}'.")

        obj = self.get_object(request, unquote(object_id))  # type: ignore[attr-defined]  # ModelAdmin method
        if obj is None:
            raise Http404("Document not found.")

        if not self.has_download_document_permission(
            request, obj=obj, field_name=field_name
        ):
            raise PermissionDenied("Permission denied")

        field_file = getattr(obj, field_name)
        if not field_file or not field_file.name:
            raise Http404("No file is attached to this record.")

        try:
            file_handle = field_file.open("rb")
        except FileNotFoundError as exc:
            raise Http404("Stored file could not be found.") from exc

        return FileResponse(
            file_handle,
            as_attachment=True,
            filename=Path(field_file.name).name,
        )

    def get_file_download_url(self, obj: models.Model, field_name: str) -> str:
        """
        Return the admin download URL for ``field_name`` on ``obj``.
        """
        info = (self.opts.app_label, self.opts.model_name)
        return reverse(
            f"{self.admin_site.name}:%s_%s_download_file" % info,
            kwargs={"object_id": obj.pk, "field_name": field_name},
        )

    def render_file_download_link(
        self,
        obj: models.Model,
        field_name: str,
        label: str = "Download",
    ) -> str:
        """
        Render a safe HTML anchor linking to the permission-gated download endpoint.
        """
        field_file = getattr(obj, field_name, None)
        if not field_file or not field_file.name:
            return "—"
        url = self.get_file_download_url(obj, field_name)
        filename = Path(field_file.name).name
        return format_html('<a href="{}">{} ({})</a>', url, label, filename)
