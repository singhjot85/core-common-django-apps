"""
Default core application bundles.
"""

from typing import Dict, List

# Core app bundle definitions.
# Bundles ensure tightly-coupled apps that must ship together are unpacked reliably.
CORE_APP_BUNDLES: Dict[str, List[str]] = {
    "$bundle_core_base": [
        "core.apps.tenants",
        "core.libraries.swappable_settings",
        "core.apps.users",
    ],
    "$bundle_crm": [
        "core.libraries.swappable_settings",
        "core.apps.users",
        "core.apps.crm",
    ],
    "$bundle_invoices": [
        "core.libraries.swappable_settings",
        "core.apps.users",
        "core.apps.crm",
        "core.apps.invoices",
    ],
    "$bundle_billing": [
        "core.apps.users",
        "core.apps.billing",
    ],
    "$bundle_integrations": [
        "core.apps.integrations",
        "core.apps.integrations.email",
        "core.apps.integrations.sms",
    ],
    "$bundle_all_core": [
        "core.apps.tenants",
        "core.libraries.swappable_settings",
        "core.apps.users",
        "core.apps.crm",
        "core.apps.invoices",
        "core.apps.billing",
        "core.apps.integrations",
        "core.apps.integrations.email",
        "core.apps.integrations.sms",
    ],
}
