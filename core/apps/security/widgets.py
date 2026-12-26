"""
Encrypted JSON widget for Django Admin extending ``admin_settings.widgets.JSONWidget``.
"""

from typing import Any

from core.libraries.admin_settings.widgets import JSONWidget


class EncryptedJSONWidget(JSONWidget):
    """
    Scrollable JSON editor adding server-side Decrypt/Encrypt toggle controls.

    Inherits ``Format`` and ``Wrap`` / ``Unwrap`` controls from ``JSONWidget``.
    The Decrypt/Encrypt button is only rendered when ``can_decrypt=True``; the
    server endpoint independently enforces ``security.decrypt_encrypted_fields``.
    """

    template_name = "security/widgets/encrypted_json_widget.html"

    class Media:
        js = ("security/js/encrypted_json_widget.js",)

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        rows: int = 12,
        wrap: bool = False,
        can_decrypt: bool = False,
        toggle_url: str = "",
        field_name: str = "",
        is_encrypted: bool = True,
    ) -> None:
        """
        Configure the widget with permission and endpoint metadata.

        Args:
            attrs (dict[str, Any], optional): Extra HTML attributes for the textarea.
            rows (int, optional): Initial visible row count. Defaults to 12.
            wrap (bool, optional): Initial soft line-wrap state. Defaults to False.
            can_decrypt (bool, optional): Whether the current user holds
                ``security.decrypt_encrypted_fields``. Defaults to False.
            toggle_url (str, optional): Admin POST endpoint URL for decrypt/encrypt.
            field_name (str, optional): Model field name owning this widget.
            is_encrypted (bool, optional): Whether the initial value is encrypted.
                Defaults to True.
        """
        self.can_decrypt = can_decrypt
        self.toggle_url = toggle_url
        self.field_name = field_name
        self.is_encrypted = is_encrypted

        merged_attrs = dict(attrs or {})
        if is_encrypted:
            merged_attrs["readonly"] = True

        super().__init__(attrs=merged_attrs, rows=rows, wrap=wrap)

    def get_context(
        self,
        name: str,
        value: Any,
        attrs: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """
        Include encryption toggle metadata for the widget template.
        """
        context = super().get_context(name, value, attrs)
        context["widget"].update(
            {
                "can_decrypt": self.can_decrypt,
                "toggle_url": self.toggle_url,
                "field_name": self.field_name,
                "is_encrypted": self.is_encrypted,
            }
        )
        return context
