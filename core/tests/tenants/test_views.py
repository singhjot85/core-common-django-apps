"""Tests for ``core.apps.tenants.api.views``."""

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from core.apps.tenants.api.views import TenantBrandingViewSet
from core.apps.tenants.factories import TenantBrandingFactory, TenantFactory
from core.apps.users.factories import UserFactory


@pytest.mark.django_db
class TestTenantBrandingViewSet:
    def test_retrieve_by_tenant_label_returns_200_for_anonymous_user(
        self, public_schema
    ):
        """Anonymous GET on branding detail returns 200 with tenant branding data."""
        tenant = TenantFactory(label="AcmeBrand")
        TenantBrandingFactory(tenant=tenant, details={"primary_color": "#112233"})
        request = APIRequestFactory().get(f"/api/v1/branding/{tenant.label}/")
        view = TenantBrandingViewSet.as_view({"get": "retrieve"})

        response = view(request, tenant_name=tenant.label)

        assert response.status_code == 200
        assert response.data["details"] == {"primary_color": "#112233"}
        assert response.data["tenant"]["label"] == "AcmeBrand"

    def test_retrieve_unknown_tenant_returns_404(self, public_schema):
        """GET for a nonexistent tenant label returns 404."""
        request = APIRequestFactory().get("/api/v1/branding/missing/")
        view = TenantBrandingViewSet.as_view({"get": "retrieve"})

        response = view(request, tenant_name="missing")

        assert response.status_code == 404

    def test_retrieve_soft_deleted_branding_returns_404(self, public_schema):
        """Soft-deleted TenantBranding is excluded by available_objects."""
        tenant = TenantFactory(label="RemovedBrand")
        branding = TenantBrandingFactory(tenant=tenant)
        branding.delete()
        request = APIRequestFactory().get(f"/api/v1/branding/{tenant.label}/")
        view = TenantBrandingViewSet.as_view({"get": "retrieve"})

        response = view(request, tenant_name=tenant.label)

        assert response.status_code == 404

    def test_list_returns_405(self, public_schema):
        """GET on branding list is disallowed and returns 405."""
        request = APIRequestFactory().get("/api/v1/branding/")
        view = TenantBrandingViewSet.as_view({"get": "list"})

        response = view(request)

        assert response.status_code == 405

    def test_post_returns_405_even_for_authenticated_user(self, public_schema):
        """POST on read-only branding viewset returns 405."""
        user = UserFactory()
        request = APIRequestFactory().post("/api/v1/branding/", {}, format="json")
        force_authenticate(request, user=user)
        view = TenantBrandingViewSet.as_view({"get": "list"})

        response = view(request)

        assert response.status_code == 405
