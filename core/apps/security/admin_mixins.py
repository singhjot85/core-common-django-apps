"""
Reusable Django Admin mixin wiring permission-gated widgets for encrypted fields.
"""

import datetime
import json
import typing
from typing import Any

from django.db import models
from django.http import HttpRequest, JsonResponse
from django.urls import path, reverse
from django.views.decorators.http import require_POST

from core.apps.security.database.fields import EncryptedFieldMixin
from core.apps.security.database.mixin import get_encrypted_fields
from core.apps.security.exceptions import SecurityError
from core.apps.security.services.key_manager import KeyManager
from core.apps.security.widgets import resolve_encrypted_widget

if typing.TYPE_CHECKING:
    from django.urls import URLPattern

DECRYPT_PERMISSION = "security.decrypt_encrypted_fields"


class EncryptedFieldAdminMixin:
    """
    Wire encrypted field widgets and a permission-gated decrypt/encrypt endpoint.

    Automatically discovers every ``EncryptedFieldMixin`` field on ``self.model``
    and attaches the matching widget from ``resolve_encrypted_widget()``. For
    models with no encrypted fields, ``get_urls()`` and ``get_form()`` are no-ops.

    Raw ciphertext is shown by default; plaintext is never decrypted unless an
    authorized user holding ``security.decrypt_encrypted_fields`` clicks
    ``Decrypt``.
    """

    opts: Any
    admin_site: Any
    model: type[models.Model]

    def has_decrypt_permission(self, request: HttpRequest) -> bool:
        """
        Return True only when ``request.user`` holds ``security.decrypt_encrypted_fields``.
        """
        return bool(request.user and request.user.has_perm(DECRYPT_PERMISSION))

    def get_urls(self) -> list["URLPattern"]:
        """
        Mount the per-object ``field-encryption/`` endpoint when encrypted fields exist.
        """
        if not get_encrypted_fields(self.model):
            return super().get_urls()  # type: ignore[misc]  # Django mixin

        info = (self.opts.app_label, self.opts.model_name)
        custom_urls = [
            path(
                "<path:object_id>/field-encryption/",
                self.admin_site.admin_view(require_POST(self.toggle_field_encryption)),
                name="%s_%s_field_encryption" % info,
            ),
        ]
        return custom_urls + super().get_urls()  # type: ignore[misc]  # Django mixin

    def get_form(
        self,
        request: HttpRequest,
        obj: models.Model | None = None,
        change: bool = False,
        **kwargs: Any,
    ) -> Any:
        """
        Attach matching encrypted widgets to every encrypted field on the form.
        """
        form_class = super().get_form(request, obj, change=change, **kwargs)  # type: ignore[misc]  # Django mixin
        encrypted_fields = get_encrypted_fields(self.model)
        if not encrypted_fields:
            return form_class

        can_decrypt = self.has_decrypt_permission(request)
        toggle_url = self._build_toggle_url(obj)

        for field in encrypted_fields:
            if field.name not in form_class.base_fields:
                continue

            raw_value = obj.__dict__.get(field.attname) if obj is not None else None
            is_encrypted = bool(
                obj is not None and field.contains_encrypted_value(raw_value)
            )
            widget_cls = resolve_encrypted_widget(field)
            form_class.base_fields[field.name].widget = widget_cls(
                can_decrypt=can_decrypt,
                toggle_url=toggle_url,
                field_name=field.name,
                is_encrypted=is_encrypted,
            )

        return form_class

    def toggle_field_encryption(
        self,
        request: HttpRequest,
        object_id: str,
    ) -> JsonResponse:
        """
        Decrypt or encrypt one ``EncryptedFieldMixin`` value for an authorized user.

        Enforces ``security.decrypt_encrypted_fields`` on every call and never
        writes to the database (changes are persisted only when saving the form).

        Args:
            request (HttpRequest): CSRF-protected POST with JSON body containing
                ``action`` (``"decrypt"`` or ``"encrypt"``), ``field``, and
                optional ``value`` (required for ``"encrypt"``).
            object_id (str): Primary key of the target model instance.

        Returns:
            JsonResponse: ``{"mode": "decrypted" | "encrypted", "value": ...}``
                on success, or ``{"error": "..."}`` with status 400/403/404.
        """
        if not self.has_decrypt_permission(request):
            return JsonResponse(
                {"error": "Permission denied: decrypt_encrypted_fields required."},
                status=403,
            )

        obj = self.get_object(request, object_id)  # type: ignore[attr-defined]  # Django mixin
        if obj is None:
            return JsonResponse({"error": "Object not found."}, status=404)

        try:
            body = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return JsonResponse({"error": "Invalid JSON request body."}, status=400)

        field = self._get_encrypted_field(body.get("field"))
        if field is None:
            return JsonResponse({"error": "Invalid encrypted field."}, status=400)

        return self._run_toggle_action(
            obj, field, body.get("action"), body.get("value")
        )

    def _build_toggle_url(self, obj: models.Model | None) -> str:
        """
        Return the reverse URL for ``field-encryption/`` on existing objects.
        """
        if obj is None or obj.pk is None:
            return ""
        info = (self.opts.app_label, self.opts.model_name)
        return reverse(
            f"{self.admin_site.name}:%s_%s_field_encryption" % info,
            args=[obj.pk],
        )

    def _get_encrypted_field(
        self,
        field_name: Any,
    ) -> EncryptedFieldMixin | None:
        """
        Resolve ``field_name`` to an ``EncryptedFieldMixin`` declared on ``self.model``.
        """
        if not isinstance(field_name, str) or not field_name:
            return None
        for field in get_encrypted_fields(self.model):
            if field.name == field_name:
                return field
        return None

    def _run_toggle_action(
        self,
        obj: models.Model,
        field: EncryptedFieldMixin,
        action: Any,
        payload_value: Any,
    ) -> JsonResponse:
        """
        Execute ``decrypt`` or ``encrypt`` using the instance's key or primary DEK.
        """
        key_manager = KeyManager()

        try:
            if action == "decrypt":
                raw = obj.__dict__.get(field.attname)
                if raw is None or not field.contains_encrypted_value(raw):
                    return JsonResponse(
                        {"mode": "decrypted", "value": _serialize_for_json(raw)}
                    )

                key = key_manager.get_key_by_id(obj.security_key_id)
                decrypted = field.decrypt_value(
                    raw,
                    instance=obj,
                    key=key,
                    key_manager=key_manager,
                )
                return JsonResponse(
                    {"mode": "decrypted", "value": _serialize_for_json(decrypted)}
                )

            if action == "encrypt":
                key = _resolve_encrypt_key(obj, key_manager)
                encrypted = field.encrypt_value(
                    payload_value,
                    instance=obj,
                    key=key,
                    key_manager=key_manager,
                )
                return JsonResponse({"mode": "encrypted", "value": encrypted})

        except SecurityError as exc:
            return JsonResponse({"error": str(exc)}, status=400)

        return JsonResponse(
            {"error": "Unsupported action. Use 'decrypt' or 'encrypt'."},
            status=400,
        )


def _resolve_encrypt_key(obj: models.Model, key_manager: KeyManager) -> Any:
    """
    Return the instance's key when active for encryption, else the primary DEK.
    """
    key_id = getattr(obj, "security_key_id", None)
    key = (
        key_manager.get_key_by_id(key_id)
        if key_id is not None
        else key_manager.get_primary_key()
    )
    if not key.can_encrypt:
        return key_manager.get_primary_key()
    return key


def _serialize_for_json(value: Any) -> Any:
    """
    Convert Python ``date``/``datetime`` values to ISO-8601 strings for JSON responses.
    """
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value


__all__ = [
    "DECRYPT_PERMISSION",
    "EncryptedFieldAdminMixin",
]
