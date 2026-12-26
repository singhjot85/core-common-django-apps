"""
Reusable Django Admin form widgets for structured JSON editing.
"""

import json
from typing import Any

from django import forms


class JSONWidget(forms.Textarea):
    """
    Scrollable textarea widget for JSON fields with Format and Wrap/Unwrap controls.

    Renders a monospace scrollable ``<textarea>`` with two equal full-width
    buttons directly underneath:
    - ``Format``: pretty-prints valid JSON (shows an inline error when invalid).
    - ``Wrap`` / ``Unwrap``: toggles soft line-wrapping inside the textarea.
    """

    template_name = "admin_settings/widgets/json_widget.html"

    class Media:
        css = {
            "all": ("admin_settings/css/json_widget.css",),
        }
        js = ("admin_settings/js/json_widget.js",)

    def __init__(
        self,
        attrs: dict[str, Any] | None = None,
        *,
        rows: int = 12,
        wrap: bool = False,
    ) -> None:
        """
        Initialize the widget with default scrollable textarea attributes.

        Args:
            attrs (dict[str, Any], optional): Extra HTML attributes for the textarea.
            rows (int, optional): Initial visible row count. Defaults to 12.
            wrap (bool, optional): Enable soft line-wrapping initially. Defaults to False.
        """
        default_attrs: dict[str, Any] = {
            "rows": rows,
            "wrap": "soft" if wrap else "off",
            "spellcheck": "false",
        }
        if attrs:
            default_attrs.update(attrs)

        css_class = str(default_attrs.get("class", "")).strip()
        if "json-widget__textarea" not in css_class.split():
            default_attrs["class"] = f"{css_class} json-widget__textarea".strip()

        self.initial_wrap = wrap
        super().__init__(attrs=default_attrs)

    def format_value(self, value: Any) -> str:
        """
        Serialize Python dicts/lists as formatted JSON; preserve raw strings.

        Keeping string values untouched allows malformed user input to round-trip
        back into the textarea on form validation errors.

        Args:
            value (Any): Raw form value (``None``, ``str``, ``dict``, ``list``, etc.).

        Returns:
            str: String representation placed inside the ``<textarea>``.
        """
        if value is None or value == "":
            return ""
        if isinstance(value, str):
            return value
        return json.dumps(value, indent=2, ensure_ascii=False)

    def get_context(
        self,
        name: str,
        value: Any,
        attrs: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """
        Add wrap state metadata to the template context.
        """
        context = super().get_context(name, value, attrs)
        context["widget"]["initial_wrap"] = self.initial_wrap
        return context
