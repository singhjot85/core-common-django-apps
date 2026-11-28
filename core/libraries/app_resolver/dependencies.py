"""
Default core application dependency graph.
"""

from typing import Dict, List

# Topological dependencies between core apps.
# Key: app path or label; Value: list of prerequisite apps required before it.
CORE_APP_DEPENDENCIES: Dict[str, List[str]] = {
    "core.apps.configurations": ["core.apps.tenants"],
    "core.apps.users": ["core.apps.tenants", "core.apps.configurations"],
    "core.apps.crm": ["core.apps.configurations", "core.apps.users"],
    "core.apps.invoices": [
        "core.apps.configurations",
        "core.apps.users",
        "core.apps.crm",
    ],
    "core.apps.integrations": ["core.apps.configurations"],
    "core.apps.integrations.email": ["core.apps.integrations"],
    "core.apps.integrations.sms": ["core.apps.integrations"],
    "core.apps.integrations.payments": ["core.apps.integrations"],
}
