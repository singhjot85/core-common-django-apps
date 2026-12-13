"""
Production fixture seeders for ``Configuration`` entries across apps.
"""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile

from core.apps.tenants import (
    get_tenant_branding_asset_model,
    get_tenant_branding_model,
    get_tenant_model,
)
from core.libraries.seeder import BaseSeeder, FileBasedLoader, GetorCreateObject
from core.libraries.seeder.exceptions import SeederDataLoaderException
from core.libraries.swappable_settings import get_configuration_model

Configuration = get_configuration_model()
Tenant = get_tenant_model()
TenantBranding = get_tenant_branding_model()
TenantBrandingAsset = get_tenant_branding_asset_model()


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


class TenantBrandingAssetFixtureSeeder(BaseSeeder):
    """
    Child fixture seeder for per-slot ``TenantBrandingAsset`` records.

    Reads asset bytes from ``assets/defaults/`` via ``set_file`` into the configured
    ``public_branding`` storage backend. Invoked via ``TenantBrandingFixtureSeeder``.
    """

    is_fixture: bool = True
    is_root: bool = False

    method = GetorCreateObject(
        model=TenantBrandingAsset,
        lookup_fields=["branding", "slot"],
        default_fields=["file"],
    )

    def set_file(self, raw_value: str) -> ContentFile:
        """Read the default asset from disk and wrap it in a Django ``ContentFile``."""
        if not isinstance(raw_value, str) or not raw_value:
            raise SeederDataLoaderException(
                "branding_asset_fixture", "Asset file path must be a non-empty string."
            )

        candidates = [
            Path(settings.BASE_DIR) / raw_value,
            Path(settings.CORE_BASE_DIR).parent / raw_value,
        ]
        source_path = next((p for p in candidates if p.is_file()), None)
        if source_path is None:
            raise SeederDataLoaderException(
                "branding_asset_fixture",
                f"Default branding asset not found: {raw_value}",
            )

        return ContentFile(source_path.read_bytes(), name=source_path.name)


class TenantBrandingFixtureSeeder(BaseSeeder):
    """
    Production fixture seeder for default public-schema ``TenantBranding`` and its assets.
    """

    is_fixture: bool = True
    tenant_type: str = getattr(settings, "TENANT_TYPE_PUBLIC", "public")

    loader = FileBasedLoader(
        dir_name="branding",
        load_method=FileBasedLoader.LOAD_INDIVIDUAL,
        is_fixture=True,
    )
    method = GetorCreateObject(
        model=TenantBranding,
        lookup_fields=["tenant"],
        default_fields=["details", "assets"],
        related_seeder_map={"assets": TenantBrandingAssetFixtureSeeder},
    )

    def set_tenant(self, value: str):
        """Resolve the target ``Tenant`` instance by ``schema_name``."""
        return Tenant.objects.get(schema_name=value)
