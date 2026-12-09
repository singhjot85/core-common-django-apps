"""
Django AppConfig for ``core.apps.scheduling``.
"""

from django.apps import AppConfig


class SchedulingConfig(AppConfig):
    """
    App configuration for the public-schema scheduling and Celery Beat app.
    """

    default_auto_field = "django.db.models.BigAutoField"
    name = "core.apps.scheduling"
    label = "scheduling"
