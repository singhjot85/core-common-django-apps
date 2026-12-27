"""
Permission-gated Django Admin widgets for all core encrypted fields.

All widgets share ``EncryptedWidgetMixin``, one stylesheet
(``security/css/encrypted_widget.css``), and one script
(``security/js/encrypted_widget.js``) to avoid duplicating toggle logic.
"""

from typing import Any

from django import forms

from core.apps.security.database.fields import (
    EncryptedCharField,
    EncryptedDateField,
    EncryptedFieldMixin,
    EncryptedJSONField,
    EncryptedTextField,
)
from core.apps.security.registry import encrypted_field_widget_registry
from core.libraries.admin_settings.widgets import JSONWidget
from core.utils.registry.class_registry import auto_register


class EncryptedWidgetMixin:
    """
    Attach encryption toggle metadata, readonly gating, and shared assets.

    Subclasses define ``value_type`` (``"text"``, ``"date"``, or ``"json"``) and
    render the shared ``data-encrypted-*`` attributes consumed by
    ``security/js/encrypted_widget.js``.
    """

    value_type: str = "text"

    class Media:
        css = {
            "all": ("security/css/encrypted_widget.css",),
        }
        js = ("security/js/encrypted_widget.js",)

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        can_decrypt: bool = False,
        toggle_url: str = "",
        field_name: str = "",
        is_encrypted: bool = True,
        **kwargs: Any,
    ) -> None:
        """
        Configure permission, endpoint, and initial encryption state metadata.

        Args:
            attrs (dict[str, Any], optional): Extra HTML attributes for the input.
            can_decrypt (bool, optional): Whether the current user holds
                ``security.decrypt_encrypted_fields``. Defaults to False.
            toggle_url (str, optional): Admin POST endpoint URL for decrypt/encrypt.
            field_name (str, optional): Model field name owning this widget.
            is_encrypted (bool, optional): Whether the initial value is encrypted.
                Defaults to True.
            **kwargs (Any): Forwarded to the parent Django widget.
        """
        self.can_decrypt = can_decrypt
        self.toggle_url = toggle_url
        self.field_name = field_name
        self.is_encrypted = is_encrypted

        merged_attrs = dict(attrs or {})
        if is_encrypted:
            merged_attrs["readonly"] = True

        css_class = str(merged_attrs.get("class", "")).strip()
        if "encrypted-widget__input" not in css_class.split():
            merged_attrs["class"] = f"{css_class} encrypted-widget__input".strip()

        super().__init__(attrs=merged_attrs, **kwargs)  # type: ignore[call-arg]  # Django widget mixin

    def get_context(
        self,
        name: str,
        value: Any,
        attrs: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """
        Include encryption toggle metadata for the widget template.
        """
        context = super().get_context(name, value, attrs)  # type: ignore[misc]  # Django widget mixin
        context["widget"].update(
            {
                "can_decrypt": self.can_decrypt,
                "toggle_url": self.toggle_url,
                "field_name": self.field_name,
                "is_encrypted": self.is_encrypted,
                "value_type": self.value_type,
            }
        )
        return context


@auto_register(encrypted_field_widget_registry, key=EncryptedCharField.__name__)
class EncryptedCharWidget(EncryptedWidgetMixin, forms.TextInput):
    """
    Single-line text input with permission-gated Decrypt/Encrypt toggle.
    """

    value_type = "text"
    template_name = "security/widgets/encrypted_field_widget.html"


@auto_register(encrypted_field_widget_registry, key=EncryptedDateField.__name__)
class EncryptedDateWidget(EncryptedWidgetMixin, forms.TextInput):
    """
    Date input with permission-gated Decrypt/Encrypt toggle.

    Uses ``type="text"`` while encrypted so the browser does not discard the
    ciphertext envelope; JS switches to ``type="date"`` only when decrypted.
    """

    value_type = "date"
    template_name = "security/widgets/encrypted_field_widget.html"

    def __init__(self, attrs: dict[str, Any] | None = None, **kwargs: Any) -> None:
        """
        Default placeholder to ISO-8601 ``YYYY-MM-DD`` format.
        """
        merged_attrs = {"placeholder": "YYYY-MM-DD"}
        if attrs:
            merged_attrs.update(attrs)
        super().__init__(attrs=merged_attrs, **kwargs)


@auto_register(encrypted_field_widget_registry, key=EncryptedTextField.__name__)
class EncryptedTextWidget(EncryptedWidgetMixin, forms.Textarea):
    """
    Multi-line textarea with permission-gated Decrypt/Encrypt toggle.
    """

    value_type = "text"
    template_name = "security/widgets/encrypted_text_widget.html"

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        rows: int = 6,
        **kwargs: Any,
    ) -> None:
        """
        Default visible textarea height to 6 rows.
        """
        merged_attrs: dict[str, Any] = {"rows": rows}
        if attrs:
            merged_attrs.update(attrs)
        super().__init__(attrs=merged_attrs, **kwargs)


@auto_register(encrypted_field_widget_registry, key=EncryptedJSONField.__name__)
class EncryptedJSONWidget(EncryptedWidgetMixin, JSONWidget):
    """
    Scrollable JSON editor adding server-side Decrypt/Encrypt toggle controls.

    Inherits ``Format`` and ``Wrap`` / ``Unwrap`` controls from ``JSONWidget``.
    """

    value_type = "json"
    template_name = "security/widgets/encrypted_json_widget.html"


def resolve_encrypted_widget(
    field: EncryptedFieldMixin,
) -> type[EncryptedWidgetMixin]:
    """
    Return the matching encrypted admin widget from ``encrypted_field_widget_registry``.

    Walks ``type(field).__mro__`` so host subclasses inherit the closest
    registered widget, defaulting to ``EncryptedCharWidget``.
    """
    for cls in type(field).__mro__:
        widget_cls = encrypted_field_widget_registry.get(cls.__name__)
        if widget_cls is not None:
            return widget_cls
    return EncryptedCharWidget


__all__ = [
    "EncryptedCharWidget",
    "EncryptedDateWidget",
    "EncryptedJSONWidget",
    "EncryptedTextWidget",
    "EncryptedWidgetMixin",
    "resolve_encrypted_widget",
]
