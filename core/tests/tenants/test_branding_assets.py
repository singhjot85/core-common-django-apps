import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, override_settings
from django_tenants.utils import get_public_schema_name, schema_context

from core.apps.tenants.constants import BrandingAssetSlotChoices
from core.apps.tenants.factories import (
    TenantBrandingAssetFactory,
    TenantBrandingFactory,
    TenantFactory,
)
from core.apps.tenants.fixtures.seeder import TenantBrandingAssetFixtureSeeder
from core.libraries.seeder.exceptions import SeederDataLoaderException
from core.utils.validators import validate_file_extension
from core.utils.views.template import CoreTemplateContextMixin


class TestBrandingAssetValidation:
    """Tests for branding asset file-type validation and dynamic slot choices."""

    @pytest.mark.parametrize(
        "filename",
        ["logo.png", "icon.SVG", "fav.ico", "hero.webp", "photo.JPG"],
    )
    def test_validate_file_extension_accepts_allowed_types(self, filename):
        """Allowed image/icon extensions pass validation regardless of case."""
        uploaded = SimpleUploadedFile(filename, b"data")

        validate_file_extension(uploaded, [".png", ".svg", ".ico", ".webp", ".jpg"])

    @pytest.mark.parametrize("filename", ["payload.exe", "script.html", "noext"])
    def test_validate_file_extension_rejects_disallowed_types(self, filename):
        """Disallowed or missing extensions raise ValidationError."""
        uploaded = SimpleUploadedFile(filename, b"data")

        with pytest.raises(ValidationError):
            validate_file_extension(uploaded, [".png", ".svg", ".ico"])

    def test_default_slots_contributed_on_app_ready(self):
        """Default branding slots are registered in BrandingAssetSlotChoices."""
        values = BrandingAssetSlotChoices.values

        assert "brand_logo" in values
        assert "favicon" in values
        assert "auth_hero" in values


@pytest.mark.django_db
class TestTenantBrandingAssetModelAndSeeder:
    """Tests for TenantBrandingAsset storage keys and fixture seeder."""

    def test_replacing_asset_changes_url(self, tmp_path):
        """Uploading a replacement file for the same slot produces a new URL."""
        storages = {
            **settings.STORAGES,
            "public_branding": {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {"location": str(tmp_path), "base_url": "/branding/"},
            },
        }
        with (
            override_settings(STORAGES=storages),
            schema_context(get_public_schema_name()),
        ):
            asset = TenantBrandingAssetFactory(
                slot="brand_logo",
                file=SimpleUploadedFile("logo.png", b"v1"),
            )
            first_url = asset.file.url

            asset.file = SimpleUploadedFile("logo.png", b"v2")
            asset.save()

            assert asset.file.url != first_url
            assert asset.file.url.startswith("/branding/tenants/")

    def test_fixture_seeder_set_file_loads_default_asset(self):
        """set_file() reads committed default asset bytes into a ContentFile."""
        seeder = TenantBrandingAssetFixtureSeeder()

        content_file = seeder.set_file("assets/defaults/brand-logo.svg")

        assert content_file.name == "brand-logo.svg"
        assert b"<svg" in content_file.read()

    def test_fixture_seeder_set_file_raises_on_missing_path(self):
        """set_file() fails fast with SeederDataLoaderException for missing files."""
        seeder = TenantBrandingAssetFixtureSeeder()

        with pytest.raises(SeederDataLoaderException):
            seeder.set_file("assets/defaults/does-not-exist.svg")


@pytest.mark.django_db
class TestBrandingContextAndIsolation:
    """Tests for scoped branding context resolution and tenant isolation."""

    def test_context_injects_only_requested_slots_and_isolates_tenants(self, tmp_path):
        """Tenant A override renders for Tenant A, never leaks to Tenant B, and omits unrequested slots."""
        storages = {
            **settings.STORAGES,
            "public_branding": {
                "BACKEND": "django.core.files.storage.FileSystemStorage",
                "OPTIONS": {"location": str(tmp_path), "base_url": "/branding/"},
            },
        }

        class ScopedView(CoreTemplateContextMixin):
            include_branding = True
            branding_assets = ("brand_logo", "favicon")
            branding_asset_fallbacks = {
                "brand_logo": "/defaults/brand-logo.svg",
                "favicon": "/defaults/favicon.svg",
                "auth_hero": "/defaults/auth-hero.svg",
            }

        with (
            override_settings(STORAGES=storages),
            schema_context(get_public_schema_name()),
        ):
            tenant_a = TenantFactory(schema_name="alpha_brand")
            tenant_b = TenantFactory(schema_name="beta_brand")
            branding_a = TenantBrandingFactory(
                tenant=tenant_a,
                details={
                    "copyright_text": "© Alpha Corp",
                    "auth_hero_title": "Alpha Hero",
                },
            )
            asset_a = TenantBrandingAssetFactory(
                branding=branding_a,
                slot="brand_logo",
                file=SimpleUploadedFile("alpha.svg", b"<svg/>"),
            )

            rf = RequestFactory()
            req_a = rf.get("/")
            req_a.tenant = tenant_a
            view_a = ScopedView()
            view_a.request = req_a
            ctx_a = view_a.get_branding_context()

            req_b = rf.get("/")
            req_b.tenant = tenant_b
            view_b = ScopedView()
            view_b.request = req_b
            ctx_b = view_b.get_branding_context()

        assert ctx_a["brand_logo_url"] == asset_a.file.url
        assert ctx_a["favicon_url"] == "/defaults/favicon.svg"
        assert ctx_a["copyright_text"] == "© Alpha Corp"
        assert ctx_a["branding_details"] == {
            "copyright_text": "© Alpha Corp",
            "auth_hero_title": "Alpha Hero",
        }
        assert ctx_a["auth_hero_title"] == "Alpha Hero"
        assert "auth_hero_url" not in ctx_a

        assert ctx_b["brand_logo_url"] == "/defaults/brand-logo.svg"
        assert ctx_b["favicon_url"] == "/defaults/favicon.svg"
        assert "auth_hero_url" not in ctx_b

    def test_serve_media_in_debug_defaults_to_false(self):
        """Private MEDIA_URL is not served by Django unless SERVE_MEDIA_IN_DEBUG is True."""
        assert settings.SERVE_MEDIA_IN_DEBUG is False
