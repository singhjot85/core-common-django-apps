"""
Production fixture seeders for ``Configuration`` entries across apps.
"""

from __future__ import annotations

from django.conf import settings

from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject
from core.libraries.swappable_settings import get_configuration_model

Configuration = get_configuration_model()


class ConfigurationSeeder(BaseSeeder):
    """
    Production fixture seeder for tenant-scoped ``Configuration`` records.

    Discovers ``fixtures/configuration/*.json`` across all ``INSTALLED_APPS`` (with
    ``APP_OVERRIDE_MAP`` core fallback) and seeds each ``interface_type`` once per
    tenant schema without overwriting existing configuration values.
    """

    is_fixture: bool = True
    tenant_type: str = getattr(settings, "TENANT_TYPE_ORGANIZATION", "organization")

    loader = FileBasedLoader(
        dir_name="configuration",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = GetorCreateObject(
        model=Configuration,
        lookup_fields=["interface_type"],
        default_fields=["name", "details"],
    )


class PublicConfigurationSeeder(BaseSeeder):
    """
    Production fixture seeder for public-schema ``Configuration`` records.

    Discovers ``fixtures/public_configuration/*.json`` across all ``INSTALLED_APPS``
    (with ``APP_OVERRIDE_MAP`` core fallback) and seeds each ``interface_type`` once
    in the ``public`` schema without overwriting existing configuration values.
    """

    is_fixture: bool = True
    tenant_type: str = getattr(settings, "TENANT_TYPE_PUBLIC", "public")

    loader = FileBasedLoader(
        dir_name="public_configuration",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = GetorCreateObject(
        model=Configuration,
        lookup_fields=["interface_type"],
        default_fields=["name", "details"],
    )
