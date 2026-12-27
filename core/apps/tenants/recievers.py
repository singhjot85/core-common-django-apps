"""
Signal receivers for tenant admin context and public tenant bootstrap.
"""

from __future__ import annotations

import typing

from django.conf import settings
from django.db import connections
from django_tenants.utils import get_public_schema_name, get_tenant

from core.apps.tenants import get_domain_model, get_tenant_model
from core.apps.tenants.constants import TenantStatus
from core.libraries.admin_settings.sites import TenantAdminSite


def ensure_public_tenant_and_domain(
    sender: object,
    using: str = "default",
    **kwargs: typing.Any,
) -> None:
    """
    Ensure the public tenant and its ``settings.BASE_URL`` domain exist after migrate.

    Runs only on the public schema and marks the tenant ``READY`` so it does not
    queue async schema provisioning (which requires the broker).
    """
    public_schema_name = get_public_schema_name()
    if connections[using].schema_name != public_schema_name:
        return

    domain_name = settings.BASE_URL.strip()
    if not domain_name:
        return

    Tenant = get_tenant_model()
    Domain = get_domain_model()

    public_tenant, _ = Tenant.objects.using(using).get_or_create(
        schema_name=public_schema_name,
        defaults={
            "label": "Public",
            "type": settings.TENANT_TYPE_PUBLIC,
            "status": TenantStatus.READY,
            "is_active": True,
        },
    )
    Domain.objects.using(using).get_or_create(
        domain=domain_name,
        defaults={
            "tenant": public_tenant,
            "is_primary": True,
            "label": "Public",
        },
    )


def add_tenant_admin_context(sender, *, site, request, context, **kwargs):
    """
    Set the tenant site's title, header, and tenant context for this request.

    Use the tenant already resolved by middleware. Public and tenantless
    requests keep the site's default context.
    """
    if not isinstance(site, TenantAdminSite):
        return

    tenant = get_tenant(request)
    if tenant is None or tenant.schema_name == get_public_schema_name():
        return

    context.update(
        site_title=tenant.schema_name,
        site_header=tenant.label or tenant.schema_name,
        tenant=tenant,
        tenant_schema_name=tenant.schema_name,
        tenant_label=tenant.label,
        tenant_public_id=tenant.public_id,
        tenant_type=tenant.type,
    )
