"""
Default core application dependency graph.
"""

from typing import Dict, List

# Topological dependencies between core apps.
# Key: app path or label; Value: list of prerequisite apps required before it.
CORE_APP_DEPENDENCIES: Dict[str, List[str]] = {
    "core.libraries.admin_settings": ["django.contrib.contenttypes"],
    "core.libraries.swappable_settings": ["core.apps.tenants"],
    "core.apps.users": ["core.apps.tenants", "core.libraries.swappable_settings"],
    "core.apps.crm": ["core.libraries.swappable_settings", "core.apps.users"],
    "core.apps.invoices": [
        "core.libraries.swappable_settings",
        "core.apps.users",
        "core.apps.crm",
    ],
    "core.apps.billing": ["core.apps.users"],
    "core.apps.integrations": ["core.libraries.swappable_settings"],
    "core.apps.integrations.email": ["core.apps.integrations"],
    "core.apps.integrations.sms": ["core.apps.integrations"],
    "core.apps.integrations.payments": ["core.apps.integrations"],
}
