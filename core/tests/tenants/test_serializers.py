"""Tests for ``core.apps.tenants.api.serializers``."""

import pytest

from core.apps.tenants.api.serializers import (
    TenantBrandingSerializer,
    TenantSerializer,
)
from core.apps.tenants.constants import DefaultBrandingAssetSlotChoices
from core.apps.tenants.factories import (
    DomainFactory,
    TenantBrandingAssetFactory,
    TenantBrandingFactory,
    TenantContactInfoFactory,
    TenantFactory,
)


@pytest.mark.django_db
class TestTenantSerializer:
    def test_serializes_primary_domain_and_contact_info(self, public_schema):
        """TenantSerializer includes nested contact info and primary domain."""
        tenant = TenantFactory(label="Acme Corp")
        DomainFactory(tenant=tenant, domain="secondary.localhost", is_primary=False)
        primary = DomainFactory(tenant=tenant, domain="acme.localhost", is_primary=True)
        TenantContactInfoFactory(tenant=tenant, contact_info={"email": "hi@acme.test"})

        data = TenantSerializer(tenant).data

        assert data["label"] == "Acme Corp"
        assert data["primary_domain"]["domain"] == primary.domain
        assert data["primary_domain"]["is_primary"] is True
        assert len(data["tenant_contact"]) == 1
        assert data["tenant_contact"][0]["contact_info"] == {"email": "hi@acme.test"}

    def test_primary_domain_is_none_when_missing(self, public_schema):
        """TenantSerializer returns None for primary_domain when tenant has no domains."""
        tenant = TenantFactory()

        data = TenantSerializer(tenant).data

        assert data["primary_domain"] is None


@pytest.mark.django_db
class TestTenantBrandingSerializer:
    def test_serializes_tenant_details_and_assets(self, public_schema):
        """TenantBrandingSerializer includes tenant, details, and asset URLs."""
        branding = TenantBrandingFactory(details={"theme": "dark"})
        TenantBrandingAssetFactory(
            branding=branding,
            slot=DefaultBrandingAssetSlotChoices.BRAND_LOGO,
        )

        data = TenantBrandingSerializer(branding).data

        assert data["details"] == {"theme": "dark"}
        assert data["tenant"]["label"] == branding.tenant.label
        assert len(data["assets"]) == 1
        assert data["assets"][0]["slot"] == DefaultBrandingAssetSlotChoices.BRAND_LOGO
        assert data["assets"][0]["url"]
