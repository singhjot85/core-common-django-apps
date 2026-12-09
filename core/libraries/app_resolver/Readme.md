# App Resolver (`core.libraries.app_resolver`)

Resolves Django application lists (`INSTALLED_APPS`, `SHARED_APPS`, `TENANT_APPS`) with support for bundle unpacking, dependency overrides, and stable topological sorting.

---

## Capabilities

1. **Direct & External Apps:** Standard strings (e.g. `"core.apps.users"`, `"rest_framework"`).
2. **Bundle Expansion:** Predefined or custom bundles (e.g. `"$bundle_crm"`, `"$bundle_core_base"`) expanded in-place without duplicating existing entries.
3. **Override Tuples:** `("users", "apps.users")` replaces target core app with host substitute in-place.
4. **Override Maps:** `{"users": "apps.users"}` applies global replacement and remaps dependency graphs.
5. **Stable Topological Sorting:** Prerequisite dependencies are placed ahead of dependents while preserving original definition order for unrelated apps.

---

## Core Usage

```python
from core.libraries.app_resolver import resolve_apps

INSTALLED_APPS, SHARED_APPS, TENANT_APPS = resolve_apps(
    project_apps=[
        ("users", "sample_project.apps.users"),
        "$bundle_crm",
    ],
    public_apps=DJANGO_TENANT_PUBLIC_APPS,
    tenant_apps=DJANGO_TENANT_PRIVATE_APPS,
    override_map={"users": "sample_project.apps.users"},
)
```

---

## Default Bundles

| Bundle | Included Apps |
| :--- | :--- |
| `$bundle_core_base` | `core.apps.tenants`, `core.libraries.swappable_settings`, `core.apps.users` |
| `$bundle_crm` | `core.libraries.swappable_settings`, `core.apps.users`, `core.apps.crm` |
| `$bundle_invoices` | `core.libraries.swappable_settings`, `core.apps.users`, `core.apps.crm`, `core.apps.invoices` |
| `$bundle_integrations` | `core.apps.integrations`, `core.apps.integrations.email`, `core.apps.integrations.sms` |
| `$bundle_all_core` | All core modular applications |
