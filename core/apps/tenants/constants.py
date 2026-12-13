from django.db.models import TextChoices
from django.utils.translation import gettext_lazy as _

from core.libraries.swappable_settings import LazyDynamicChoices


class TenantTypeChoices(TextChoices):
    """ """

    ORGANIZATION = "organization", _("Organization")


class TenantStatus(TextChoices):
    """
    Tenant Status Choices
    """

    PROVISIONING = "provisioning", "Provisioning"
    READY = "ready", "Ready"
    FAILED = "failed", "Failed"


class TenantContactInfoChoices(TextChoices):
    """
    Tenant Contact Information Choices
    """

    EMAIL = "email", _("Email")
    ADDRESS = "address", _("Address")
    PHONE = "phone", _("phone")


class DefaultBrandingAssetSlotChoices(TextChoices):
    """
    Default asset slots contributed to ``BrandingAssetSlotChoices`` on app ready.
    """

    BRAND_LOGO = "brand_logo", _("Brand Logo")
    FAVICON = "favicon", _("Favicon")
    AUTH_HERO = "auth_hero", _("Auth Hero Image")


BrandingAssetSlotChoices = LazyDynamicChoices()


def get_branding_asset_slot_choices() -> list[tuple]:
    """Return runtime branding asset slot choices from ``BrandingAssetSlotChoices``."""
    return BrandingAssetSlotChoices.choices
