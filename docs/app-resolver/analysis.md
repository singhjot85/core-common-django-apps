# Analysis: Django App Sorting, Ordering, Dependency Override Map, and App Bundles Resolver

**Issue:** [#31](https://github.com/singhjot85/core-common-django-apps/issues/31)
**Status:** In Review (Phase 1)

---

## 1. Input and Output Contracts

### Input
- `project_apps`: List of app specifications:
  - Direct app name: `"core.apps.users"`
  - External app name: `"rest_framework"`, `"django_tenants"`
  - Bundle expansion name: `"$bundle_<bundle_name>"` (e.g. `"$bundle_core"`, `"$bundle_crm"`)
  - Override tuple: `("target_app_label_or_path", "replacement_app_path")`, e.g. `("users", "apps.users")`
- `public_apps` (optional): App specifications for `SHARED_APPS` (django-tenants public schema). Defaults to core's public app list.
- `tenant_apps` (optional): App specifications for `TENANT_APPS` (django-tenants tenant schema). Defaults to core's tenant app list.
- `override_map` (optional): Dict of `{"target_label_or_path": "replacement_app_path"}`.
- `bundles` (optional): Dict of `{"bundle_name": ["app1", "app2", ...]}`.
- `dependencies` (optional): Dict of `{"app_name_or_label": ["dep_app1", "dep_app2", ...]}`.

### Output
- `AppResolverResult` (or dict / tuple):
  - `installed_apps: list[str]`
  - `shared_apps: list[str]`
  - `tenant_apps: list[str]`
- Standalone list resolver: `resolve_app_list(apps, ...)` returning `list[str]`.

---

## 2. Reuse vs New
- **New Reusable Library:** `core/libraries/app_resolver/` containing:
  - `resolver.py`: `AppResolver`, `resolve_apps`, `resolve_app_list`.
  - `bundles.py`: Default core bundles registry (`CORE_APP_BUNDLES`).
  - `dependencies.py`: Default core dependency graph (`CORE_APP_DEPENDENCIES`).
  - `exceptions.py`: `AppResolverError`, `AppDependencyCycleError`, `AppBundleNotFoundError`.
  - `tests/test_resolver.py`: Unit tests for bundle expansion, override tuples, override maps, topological sort, deduplication, order preservation, and error cases.
- **Settings Integration:** Wire into `core/config/settings/base_models.py` and `core/config/settings/base.py` so core and consuming host projects use `resolve_apps(...)` cleanly.

---

## 3. Database
- **N/A**: Pure configuration/settings resolver. No DB models, migrations, or database queries.

---

## 4. Caching, Async, Cron
- **N/A**: Runs once at Django startup / settings evaluation. No caching, Celery tasks, or crons needed.

---

## 5. Failure Policy per Case
- **Circular dependency:** Raise `AppDependencyCycleError` with the cycle path.
- **Undefined bundle (`$bundle_missing`):** Raise `AppBundleNotFoundError` with available bundles listed.
- **Invalid specification:** Raise `AppResolverError` on invalid types (not str, not 2-tuple).
- **Fast failure:** No silent fallbacks or swallowed errors (per AGENTS.md rule 7).

---

## 6. Retries
- **N/A**: In-memory synchronous resolution at settings import time.

---

## 7. Logging
- Uses standard Python logging (`logging.getLogger("core.libraries.app_resolver")`):
  - Debug logs for bundle unpacking and override replacements.
  - Never logs secrets.

---

## 8. Tenancy
- Supports multi-tenancy natively by resolving both `SHARED_APPS` (public schema) and `TENANT_APPS` (tenant schema), as well as combined `INSTALLED_APPS`.
- Respects `core.apps.users` existing in both public and tenant schemas.

---

## 9. Data
- **N/A**: No fixtures or seed data.

---

## 10. Settings
- Defined in `core/config/settings/base_models.py` and `base.py`:
  - Default core bundles (`CORE_APP_BUNDLES`).
  - Default dependency map (`CORE_APP_DEPENDENCIES`).
  - Calling `resolve_apps(...)` to produce `INSTALLED_APPS`, `SHARED_APPS`, `TENANT_APPS`.

---

## 11. Libraries vs Utils
- Belongs in `core/libraries/app_resolver/`:
  - Standalone, zero-app-coupling building block.
  - Does not import from `core.apps.*`.
  - Test suite isolated in `core/libraries/app_resolver/tests/`.

---

## 12. Backup Need
- **N/A**: No database mutation or schema migration.

---

## 13. Docs Impact
- Update `core/libraries/Readme.md` to register `app_resolver`.
- Add `core/libraries/app_resolver/Readme.md` documenting usage and contracts.
- Document in `core/config/settings/base_models.py` for host project authors.
