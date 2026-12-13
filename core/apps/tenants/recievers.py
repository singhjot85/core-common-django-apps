"""
Add request tenant metadata to the tenant admin site context.
"""

from django_tenants.utils import get_public_schema_name, get_tenant

from core.libraries.admin_settings.sites import TenantAdminSite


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
