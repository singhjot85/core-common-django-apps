"""
Jinja2 URL and static asset resolution globals.
"""

from django.templatetags.static import static
from django.urls import reverse

from core.utils.views.labels import resolve_labels

CORE_URLS = {
    "static": static,
    "url": reverse,
    "resolve_labels": resolve_labels,
}

CORE_URL_SANDBOX = {"static": static}
