"""
Declarative API URL path mappings for core tenant and public schemas.
"""

# (file_path, api_path)
core_tenant_url_mapping = (
    ("core.apps.users.urls", "users"),
    ("core.apps.crm.urls", "customers"),
    ("core.apps.billing.urls", "billing"),
)

core_public_url_mapping = (("core.apps.users.urls", "users"),)
