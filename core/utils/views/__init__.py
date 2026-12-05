"""
View utilities package for server-rendered templates and localized UI labels.
"""

from core.utils.views.labels import LabelDict, resolve_labels
from core.utils.views.template import (
    CoreTemplateContextMixin,
    CoreTemplateView,
    SetLanguageView,
    get_auth_redirect_url,
    is_safe_redirect_url,
)

__all__ = [
    "CoreTemplateContextMixin",
    "CoreTemplateView",
    "LabelDict",
    "SetLanguageView",
    "get_auth_redirect_url",
    "is_safe_redirect_url",
    "resolve_labels",
]
