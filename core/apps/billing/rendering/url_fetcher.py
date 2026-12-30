"""
Restricted WeasyPrint URL fetcher for static assets and inline data URIs.

Allows only ``data:`` URIs and assets resolved from configured static/storage
roots. Every other external URL (http, https, file, etc.) is rejected.
"""

import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from django.conf import settings
from django.contrib.staticfiles import finders
from weasyprint import default_url_fetcher

from .exceptions import TemplateRenderError


def billing_url_fetcher(url: str) -> dict[str, Any]:
    """
    Resolve only safe asset URLs for WeasyPrint rendering.

    - ``data:`` URIs pass through WeasyPrint's built-in handler.
    - Paths under ``settings.STATIC_URL`` are read via Django's staticfiles
      finders or ``STATIC_ROOT`` without issuing network requests.
    - URLs matching an explicitly configured storage origin in
      ``settings.MEDIA_URL`` are allowed through WeasyPrint's fetcher.
    - All other external URLs raise ``TemplateRenderError``.
    """
    parsed = urlparse(url)
    if parsed.scheme == "data":
        return default_url_fetcher(url)

    static_result = _fetch_static_asset(url, parsed.path)
    if static_result is not None:
        return static_result

    if _is_allowed_storage_url(url):
        return default_url_fetcher(url)

    raise TemplateRenderError(f"Blocked external URL in billing template: {url}")


def _fetch_static_asset(url: str, path: str) -> dict[str, Any] | None:
    """
    Load a configured static asset directly from staticfiles finders or STATIC_ROOT.
    """
    static_url = settings.STATIC_URL
    if not static_url:
        return None
    if not (url.startswith(static_url) or path.startswith(static_url)):
        return None

    rel_path = unquote(path.removeprefix(static_url)).lstrip("/")
    if not rel_path or ".." in Path(rel_path).parts:
        raise TemplateRenderError(f"Invalid static asset path: {url}")

    resolved = finders.find(rel_path)
    if resolved is None and settings.STATIC_ROOT:
        candidate = (Path(settings.STATIC_ROOT) / rel_path).resolve()
        static_root = Path(settings.STATIC_ROOT).resolve()
        if candidate.is_relative_to(static_root) and candidate.is_file():
            resolved = str(candidate)

    if resolved is None:
        raise TemplateRenderError(f"Static asset not found: {url}")

    mime_type, _ = mimetypes.guess_type(resolved)
    return {
        "string": Path(resolved).read_bytes(),
        "mime_type": mime_type or "application/octet-stream",
        "redirected_url": url,
    }


def _is_allowed_storage_url(url: str) -> bool:
    """
    Allow absolute HTTP(S) URLs only when they share the configured storage origin.
    """
    media_url = settings.MEDIA_URL
    if not media_url or not media_url.startswith(("http://", "https://")):
        return False

    media_parsed = urlparse(media_url)
    target_parsed = urlparse(url)
    return (
        target_parsed.scheme == media_parsed.scheme
        and target_parsed.netloc == media_parsed.netloc
        and target_parsed.path.startswith(media_parsed.path)
    )
