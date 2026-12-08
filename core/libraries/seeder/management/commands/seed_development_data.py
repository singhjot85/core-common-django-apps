"""
Management command to seed development tenants and development data in two atomic transactions.
"""

from __future__ import annotations

import json
import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.apps.tenants import get_domain_model, get_tenant_model
from core.libraries.seeder.runner import SeedDevelopmentData
from core.utils.autodiscovery import AutoDiscovery
from core.utils.checks import is_development, is_multi_tenant
from core.utils.database import get_public_schema_name


def _filter_fields(kls, **kwargs) -> dict:
    """
    Filter ``kwargs`` to fields present on ``kls._meta.fields``.
    """
    return {
        field.name: kwargs[field.name]
        for field in kls._meta.fields
        if field.name in kwargs
    }


def _create_tenant(schema_name: str, domain: str, **kwargs):
    """
    Create or retrieve a tenant and its primary domain.
    """
    if not is_multi_tenant():
        return None

    Tenants = get_tenant_model()
    Domain = get_domain_model()

    tenant_label = " ".join(schema_name.split("_")).title()
    tenant, created = Tenants.objects.get_or_create(
        schema_name=schema_name,
        is_active=True,
        defaults={"label": tenant_label, **_filter_fields(Tenants, **kwargs)},
    )
    Domain.objects.get_or_create(
        tenant=tenant,
        defaults={
            "domain": domain,
            "label": tenant_label,
            **_filter_fields(Domain, **kwargs),
        },
    )
    if created:
        return tenant
    return None


def _seed_dev_tenants(*, sync_migrate: bool = True) -> list[str]:
    """
    Seed development tenants from ``settings.DEV_SETUP_DIR / 'tenants.json'``.

    When ``sync_migrate`` is True and multi-tenancy is enabled, runs
    ``migrate_schemas`` synchronously for each newly created tenant.
    """
    tenants: list[str] = []
    created_schemas: list[str] = []

    publicdomain = getattr(settings, "BASE_URL", "localhost")
    tenant = _create_tenant(get_public_schema_name(), publicdomain)
    if tenant:
        tenants.append(tenant.label)
        created_schemas.append(tenant.schema_name)

    dev_setup_dir = getattr(settings, "DEV_SETUP_DIR", None)
    if dev_setup_dir:
        file_path = os.path.join(str(dev_setup_dir), "tenants.json")
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            for tenant_data in data or []:
                tenant = _create_tenant(
                    tenant_data.pop("schema_name"),
                    tenant_data.pop("domain"),
                    **tenant_data,
                )
                if tenant:
                    tenants.append(tenant.label)
                    created_schemas.append(tenant.schema_name)

    if sync_migrate and is_multi_tenant():
        for schema_name in created_schemas:
            call_command("migrate_schemas", schema_name=schema_name, verbosity=0)

    return tenants


def auto_discover_seeders() -> list:
    """
    Discover development seeders under ``settings.DEV_SETUP_DIR``.
    """
    dev_setup_dir = getattr(settings, "DEV_SETUP_DIR", None)
    if not dev_setup_dir or not os.path.exists(dev_setup_dir):
        return []

    dev_discovery = AutoDiscovery(
        root_path=str(dev_setup_dir),
        scan_all=True,
        scan_depth=4,
        file_name=["seeder.py", "seeders.py"],
    )
    return dev_discovery.autodiscover()


class Command(BaseCommand):
    """
    Seed development tenants and development data in two atomic transactions.
    """

    help = "Seed development tenants and dev data from DEV_SETUP_DIR."

    def handle(self, *args, **options):
        if not is_development():
            raise CommandError(
                "seed_development_data can only be executed in a development environment."
            )

        self.stdout.write(self.style.NOTICE("1/2 Seeding development tenants..."))
        with transaction.atomic():
            tenants = _seed_dev_tenants(sync_migrate=True)
        self.stdout.write(self.style.SUCCESS(f"Tenants seeded: {tenants}"))

        self.stdout.write(self.style.NOTICE("2/2 Seeding development data..."))
        with transaction.atomic():
            auto_discover_seeders()
            SeedDevelopmentData().run()
        self.stdout.write(
            self.style.SUCCESS("Development seeding completed successfully.")
        )
