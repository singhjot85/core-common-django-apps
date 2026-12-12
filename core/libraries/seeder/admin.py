"""
Contribute the seeder admin page to the core admin sites.
"""

from functools import partial

from django.urls import path

from core.libraries.admin_settings.signals import admin_urls_ready
from core.libraries.seeder.views import fixture_management


def register_fixture_management_urls(sender, *, site, **kwargs):
    """
    Mount the fixture management page on whichever core admin site asks.

    The admin site wraps the view with its own access checks.
    """
    return [
        path(
            "fixture-management/",
            site.admin_view(partial(fixture_management, site=site)),
            name="fixture_management",
        )
    ]


admin_urls_ready.connect(
    register_fixture_management_urls,
    dispatch_uid="seeder.register_fixture_management_urls",
)
