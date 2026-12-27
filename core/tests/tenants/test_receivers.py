"""Tests for ``core.apps.tenants.recievers.add_tenant_admin_context``."""

from types import SimpleNamespace

import pytest
from django.conf import settings
from django.test import RequestFactory, override_settings

from core.apps.tenants import get_domain_model, get_tenant_model
from core.apps.tenants.constants import TenantStatus
from core.apps.tenants.factories import TenantFactory
from core.apps.tenants.recievers import (
    add_tenant_admin_context,
    ensure_public_tenant_and_domain,
)
from core.libraries.admin_settings.sites import TenantAdminSite


@pytest.mark.django_db
class TestAddTenantAdminContext:
    def test_ignores_non_tenant_admin_site(self, public_schema):
        """Non-TenantAdminSite instances leave the context dict unchanged."""
        request = RequestFactory().get("/")
        context = {"site_title": "Default"}

        add_tenant_admin_context(
            sender=None, site=object(), request=request, context=context
        )

        assert context == {"site_title": "Default"}

    def test_ignores_public_tenant_request(self, public_schema):
        """Requests on the public schema keep default site context."""
        site = TenantAdminSite(name="tenant_admin")
        request = RequestFactory().get("/")
        request.tenant = SimpleNamespace(schema_name="public")
        context = {"site_title": "Default"}

        add_tenant_admin_context(
            sender=None, site=site, request=request, context=context
        )

        assert context == {"site_title": "Default"}

    def test_populates_context_for_tenant_request(self, public_schema):
        """Non-public tenant requests populate title, header, and tenant metadata."""
        site = TenantAdminSite(name="tenant_admin")
        tenant = TenantFactory(schema_name="acme_schema", label="Acme")
        request = RequestFactory().get("/")
        request.tenant = tenant
        context = {}

        add_tenant_admin_context(
            sender=None, site=site, request=request, context=context
        )

        assert context["site_title"] == "acme_schema"
        assert context["site_header"] == "Acme"
        assert context["tenant"] is tenant
        assert context["tenant_schema_name"] == "acme_schema"
        assert context["tenant_label"] == "Acme"
        assert context["tenant_public_id"] == tenant.public_id
        assert context["tenant_type"] == tenant.type

    def test_blank_label_falls_back_to_schema_name_for_header(self, public_schema):
        """Blank tenant label falls back to schema_name for site_header."""
        site = TenantAdminSite(name="tenant_admin")
        tenant = TenantFactory(schema_name="blank_label_schema", label="")
        request = RequestFactory().get("/")
        request.tenant = tenant
        context = {}

        add_tenant_admin_context(
            sender=None, site=site, request=request, context=context
        )

        assert context["site_header"] == "blank_label_schema"


@pytest.mark.django_db
class TestEnsurePublicTenantAndDomain:
    def test_creates_public_tenant_and_base_url_domain_idempotently(
        self, public_schema
    ):
        """Running the receiver creates public tenant (READY) and BASE_URL domain once."""
        Tenant = get_tenant_model()
        Domain = get_domain_model()

        with override_settings(BASE_URL="core.localhost"):
            ensure_public_tenant_and_domain(sender=None)
            ensure_public_tenant_and_domain(sender=None)

        tenant = Tenant.objects.get(schema_name="public")
        assert tenant.type == settings.TENANT_TYPE_PUBLIC
        assert tenant.status == TenantStatus.READY
        assert (
            Domain.objects.filter(domain="core.localhost", tenant=tenant).count() == 1
        )

    def test_skips_when_not_on_public_schema(self):
        """Receiver does nothing when invoked inside a tenant schema."""
        Domain = get_domain_model()
        initial_count = Domain.objects.filter(domain="tenant-only.localhost").count()

        with override_settings(BASE_URL="tenant-only.localhost"):
            ensure_public_tenant_and_domain(sender=None)

        assert (
            Domain.objects.filter(domain="tenant-only.localhost").count()
            == initial_count
        )
