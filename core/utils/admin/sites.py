"""
Forward legacy admin site imports to the admin settings library.
"""

from core.libraries.admin_settings.sites import (
    PublicAdminSite,
    TenantAdminSite,
    private_admin_site,
    public_admin_site,
)

__all__ = [
    "PublicAdminSite",
    "TenantAdminSite",
    "private_admin_site",
    "public_admin_site",
]
