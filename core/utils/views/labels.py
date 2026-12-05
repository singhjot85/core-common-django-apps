"""
Centralized UI labels with required JSON base, optional DB overrides, and humanized fallback.

Resolution Priority:
1. Backend view/context overrides (explicit ``labels={...}`` dict).
2. Database-backed ``Configuration`` (<module>_template_label) when ``USE_DB_TEMPLATE_LABELS`` is enabled.
3. Required JSON label file (``TEMPLATE_LABELS_FILES`` or fixture JSON).
4. Humanized title-case fallback for unregistered keys (e.g. ``sign_in`` -> ``Sign In``).
"""

import json
import logging
from pathlib import Path
from typing import Any

from django.conf import settings

from core.apps.configurations import (
    app_settings as configurations_app_settings,
    get_configuration_model,
)

LOGGER = logging.getLogger(__name__)


def get_current_ui_language() -> str:
    """
    Determine the project-wide UI language using ``settings.LANGUAGE_CODE``.

    Returns:
        str: ISO language code string (e.g. ``en``, ``es``). Defaults to ``en``.
    """
    return getattr(settings, "LANGUAGE_CODE", "en")


def extract_label_for_language(value: Any, language: str) -> Any:
    """
    Extract a localized string from a language-keyed dict, falling back to ``en``.

    Empty string values for the requested language are treated as missing and
    fall back to ``en``.

    Args:
        value (Any): Multilingual mapping dictionary or raw string.
        language (str): Target language code.

    Returns:
        Any: Localized string, English fallback, or the original value.
    """
    if isinstance(value, dict):
        return value.get(language) or value.get("en")
    return value


def get_json_template_labels(
    interface_type: str,
    file_path: str | Path | None = None,
) -> dict[str, Any]:
    """
    Load required template labels from a JSON file.

    Resolves the JSON path from ``file_path`` or ``settings.TEMPLATE_LABELS_FILES[interface_type]``.

    Args:
        interface_type (str): Configuration interface key.
        file_path (str | Path | None, optional): Explicit JSON file path override.
            Defaults to None.

    Returns:
        dict[str, Any]: Dictionary of label keys mapped to strings or language dicts.

    Raises:
        FileNotFoundError:
        - ``interface_type`` is not configured in ``TEMPLATE_LABELS_FILES`` and no ``file_path`` was given.
        - The resolved JSON file does not exist.
        ValueError:
        - The JSON payload is invalid or does not contain a dictionary of labels.
    """
    if file_path:
        resolved_path = Path(file_path)
    else:
        configured = getattr(settings, "TEMPLATE_LABELS_FILES", {}).get(interface_type)
        if not configured:
            raise FileNotFoundError(
                f"No template labels JSON configured for '{interface_type}' in TEMPLATE_LABELS_FILES."
            )
        resolved_path = Path(configured)

    if not resolved_path.is_file():
        raise FileNotFoundError(
            f"Required template labels JSON file not found for '{interface_type}': {resolved_path}"
        )

    data = json.loads(resolved_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(
            f"Template labels JSON for '{interface_type}' must be a JSON object: {resolved_path}"
        )

    labels_source = data.get("details") or data.get("labels") or data
    if not isinstance(labels_source, dict):
        raise ValueError(
            f"Template labels JSON 'details'/'labels' for '{interface_type}' must be an object."
        )
    return labels_source


def get_db_template_labels(
    interface_type: str,
    language: str | None = None,
    *,
    extract_language: bool = True,
) -> dict[str, Any]:
    """
    Retrieve template labels from the Configuration database table or cache.

    If the database is unreachable, unmigrated, or configuration is not found,
    returns an empty dictionary so JSON and humanized fallbacks apply cleanly.

    Args:
        interface_type (str): Configuration interface key.
        language (str | None, optional): Target language code when ``extract_language``
            is True. Defaults to None (resolved via ``get_current_ui_language``).
        extract_language (bool, optional): Whether to extract single-language strings
            from language-keyed dicts. Defaults to True.

    Returns:
        dict[str, Any]: Dictionary of label keys mapped to translated strings or raw language dicts.
    """
    if extract_language and not language:
        language = get_current_ui_language()

    try:
        Configuration = get_configuration_model()
        config_details = Configuration.get_configuration(interface_type)

        if isinstance(config_details, dict):
            labels_source = config_details.get("labels", config_details)
            if isinstance(labels_source, dict):
                if not extract_language:
                    return dict(labels_source)
                return {
                    k: extract_label_for_language(v, language)
                    for k, v in labels_source.items()
                }
    except Exception as exc:
        LOGGER.debug(
            "Could not load database configuration '%s' (fallback to JSON/humanized labels): %s",
            interface_type,
            exc,
        )

    return {}


class LabelDict(dict):
    """
    Language-aware dictionary proxy for template labels.

    Accepts flat strings or language-keyed dictionaries (e.g. ``{"en": "Sign In", "es": "Iniciar sesión"}``)
    and resolves lookups (``[]``, ``.attr``, ``.get()``) to the configured ``lang``.

    Priority:
    1. Custom backend-provided label (if present in backend dict).
    2. Default label (from DB overrides / required JSON).
    3. Humanized title-case fallback based on key name if not found.
    """

    def __init__(
        self,
        backend_labels: dict[str, Any] | None = None,
        defaults: dict[str, Any] | None = None,
        lang: str | None = None,
    ):
        """
        Initialize LabelDict with optional backend overrides, defaults, and target language.

        Args:
            backend_labels (dict[str, Any] | None, optional): Explicit dictionary overrides.
                Defaults to None.
            defaults (dict[str, Any] | None, optional): Default label mapping (JSON/DB).
                Defaults to None.
            lang (str | None, optional): Target language code for lookups. Defaults to None
                (resolved via ``get_current_ui_language()``).
        """
        super().__init__()
        self.lang = lang or get_current_ui_language()
        self.defaults = defaults or {}
        if backend_labels:
            if isinstance(backend_labels, LabelDict):
                self.update(backend_labels)
            elif isinstance(backend_labels, dict):
                self.update({k: v for k, v in backend_labels.items() if v is not None})

    def __getitem__(self, key: str) -> Any:
        """
        Retrieve localized label by key with humanized title-case fallback.

        Args:
            key (str): Label identifier key.

        Returns:
            Any: Localized explicit override, default, or title-cased fallback.
        """
        if key in self:
            return extract_label_for_language(super().__getitem__(key), self.lang)
        if key in self.defaults:
            return extract_label_for_language(self.defaults[key], self.lang)
        return key.replace("_", " ").title()

    def __getattr__(self, key: str) -> Any:
        """
        Enable dot-notation attribute access for template rendering ease.

        Args:
            key (str): Label identifier key.

        Returns:
            Any: Localized resolved label value.
        """
        return self[key]

    def get(self, key: str, default: Any = None) -> Any:
        """
        Retrieve localized label by key with custom default or humanized fallback.

        Args:
            key (str): Label identifier key.
            default (Any, optional): Explicit default if key is not found. Defaults to None.

        Returns:
            Any: Localized label string or default value.
        """
        if key in self:
            return extract_label_for_language(super().get(key), self.lang)
        if key in self.defaults:
            return extract_label_for_language(self.defaults[key], self.lang)
        if default is not None:
            return extract_label_for_language(default, self.lang)
        return key.replace("_", " ").title()


def resolve_labels(
    interface_type: str,
    backend_labels: Any = None,
    language: str | None = None,
    file_path: str | Path | None = None,
) -> LabelDict:
    """
    Resolve template labels with prioritized fallback layering.

    Priority:
    1. Explicit backend view/context overrides (``backend_labels``).
    2. Database-backed ``Configuration`` when ``USE_DB_TEMPLATE_LABELS`` is enabled.
    3. Required JSON template labels file.
    4. Humanized title-case fallback based on key name if not found.

    Args:
        interface_type (str): Configuration interface key.
        backend_labels (Any, optional): Explicit dictionary of label overrides from view context.
            Defaults to None.
        language (str | None, optional): Target language code. Defaults to None.
        file_path (str | Path | None, optional): Explicit JSON file path override.
            Defaults to None.

    Returns:
        LabelDict: Language-aware dictionary resolving labels with fallbacks.
    """
    resolved_lang = language or get_current_ui_language()

    if isinstance(backend_labels, LabelDict):
        if backend_labels.lang == resolved_lang:
            return backend_labels
        return LabelDict(
            backend_labels=dict(backend_labels),
            defaults=backend_labels.defaults,
            lang=resolved_lang,
        )

    json_labels = get_json_template_labels(interface_type, file_path=file_path)
    if configurations_app_settings.USE_DB_TEMPLATE_LABELS:
        db_labels = get_db_template_labels(
            interface_type=interface_type, extract_language=False
        )
        defaults = {**json_labels, **db_labels}
    else:
        defaults = json_labels

    custom_labels = backend_labels if isinstance(backend_labels, dict) else None

    return LabelDict(
        backend_labels=custom_labels, defaults=defaults, lang=resolved_lang
    )
