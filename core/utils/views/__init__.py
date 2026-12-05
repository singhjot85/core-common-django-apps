"""
View utilities package for server-rendered templates and localized UI labels.
"""

from core.utils.views.labels import LabelDict, resolve_labels
from core.utils.views.template import BaseTemplateView

__all__ = [
    "BaseTemplateView",
    "LabelDict",
    "resolve_labels",
]
