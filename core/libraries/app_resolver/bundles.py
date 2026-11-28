"""
Default core application bundles.
"""

from typing import Dict, List

# Core app bundle definitions.
# Bundles ensure tightly-coupled apps that must ship together are unpacked reliably.
CORE_APP_BUNDLES: Dict[str, List[str]] = {
    "$bundle_core_base": [
        "core.apps.tenants",
        "core.apps.configurations",
        "core.apps.users",
    ],
    "$bundle_crm": [
        "core.apps.configurations",
        "core.apps.users",
        "core.apps.crm",
    ],
    "$bundle_invoices": [
        "core.apps.configurations",
        "core.apps.users",
        "core.apps.crm",
        "core.apps.invoices",
    ],
    "$bundle_integrations": [
        "core.apps.integrations",
        "core.apps.integrations.email",
        "core.apps.integrations.sms",
    ],
    "$bundle_all_core": [
        "core.apps.tenants",
        "core.apps.configurations",
        "core.apps.users",
        "core.apps.crm",
        "core.apps.invoices",
        "core.apps.integrations",
        "core.apps.integrations.email",
        "core.apps.integrations.sms",
    ],
}
