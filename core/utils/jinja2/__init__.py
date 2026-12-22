"""
Jinja2 integration utilities for the core framework.

Provides the Django UI backend and the model-bound database template sandbox.
"""

from .backend import Jinja2Backend
from .environment import environment_for_model, jinja2_environment

__all__ = [
    "Jinja2Backend",
    "jinja2_environment",
    "environment_for_model",
]
