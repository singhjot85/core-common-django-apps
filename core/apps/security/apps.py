"""
Django AppConfig for the core security framework.
"""

from django.apps import AppConfig


class SecurityConfig(AppConfig):
    """
    AppConfig for the core security framework.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.security"
    label = "security"
    verbose_name = "Security"
