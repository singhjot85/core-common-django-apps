"""
Model factories for the tenants application.
"""

import factory

from core.apps.tenants import (
    get_domain_model,
    get_tenant_branding_asset_model,
    get_tenant_branding_model,
    get_tenant_contact_info_model,
    get_tenant_model,
)
from core.apps.tenants.constants import (
    DefaultBrandingAssetSlotChoices,
    TenantContactInfoChoices,
    TenantStatus,
    TenantTypeChoices,
)

Tenant = get_tenant_model()
Domain = get_domain_model()
TenantBranding = get_tenant_branding_model()
TenantBrandingAsset = get_tenant_branding_asset_model()
TenantContactInfo = get_tenant_contact_info_model()


class TenantFactory(factory.django.DjangoModelFactory):
    """Factory for generating Tenant instances."""

    class Meta:
        model = Tenant

    schema_name = factory.Sequence(lambda n: f"tenant_{n}")
    label = factory.Sequence(lambda n: f"Tenant {n}")
    is_active = True
    status = TenantStatus.READY
    type = TenantTypeChoices.ORGANIZATION


class DomainFactory(factory.django.DjangoModelFactory):
    """Factory for generating Domain instances."""

    class Meta:
        model = Domain

    domain = factory.Sequence(lambda n: f"tenant-{n}.localhost")
    tenant = factory.SubFactory(TenantFactory)
    is_primary = True


class TenantBrandingFactory(factory.django.DjangoModelFactory):
    """Factory for generating TenantBranding instances."""

    class Meta:
        model = TenantBranding

    tenant = factory.SubFactory(TenantFactory)


class TenantBrandingAssetFactory(factory.django.DjangoModelFactory):
    """Factory for generating TenantBrandingAsset instances."""

    class Meta:
        model = TenantBrandingAsset

    branding = factory.SubFactory(TenantBrandingFactory)
    slot = DefaultBrandingAssetSlotChoices.BRAND_LOGO
    file = factory.django.FileField(filename="logo.png", data=b"fake-image-bytes")


class TenantContactInfoFactory(factory.django.DjangoModelFactory):
    """Factory for generating TenantContactInfo instances."""

    class Meta:
        model = TenantContactInfo

    tenant = factory.SubFactory(TenantFactory)
    contact_type = TenantContactInfoChoices.EMAIL
    contact_info = factory.LazyFunction(lambda: {"email": "admin@example.com"})
