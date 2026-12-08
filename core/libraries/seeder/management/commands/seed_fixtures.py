"""
Management command to discover and run production fixture seeders across ``INSTALLED_APPS``.
"""

from __future__ import annotations

import os

from django.apps import apps
from django.core.management.base import BaseCommand

from core.libraries.seeder.runner import SeedFixtures
from core.utils.autodiscovery import AutoDiscovery


def autodiscover_fixtures() -> list:
    """
    Discover and import ``seeder.py`` / ``seeders.py`` under ``<app>/fixtures/`` for all installed apps.
    """
    discovered = []
    for app_config in apps.get_app_configs():
        fixtures_dir = os.path.join(app_config.path, "fixtures")
        if os.path.exists(fixtures_dir):
            discovery = AutoDiscovery(
                root_path=fixtures_dir,
                scan_all=True,
                scan_depth=2,
                file_name=["seeder.py", "seeders.py"],
            )
            discovered.extend(discovery.autodiscover())
    return discovered


class Command(BaseCommand):
    """
    Run production fixture seeders (safe in both development and production).
    """

    help = "Discover and run production fixture seeders across INSTALLED_APPS."

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Autodiscovering fixture seeders..."))
        autodiscover_fixtures()

        self.stdout.write(self.style.NOTICE("Running fixture seeders..."))
        SeedFixtures().run()
        self.stdout.write(self.style.SUCCESS("Fixture seeding completed successfully."))
