# URLs Refactoring (`urls-refac`) — Phase 1 Analysis

## Goal
Core owns `ROOT_URLCONF` (`core.config.urls`) and `PUBLIC_SCHEMA_URLCONF` (`core.config.public_urls`), defining the top-level URL structure via Django settings so host projects override URL settings instead of re-implementing `ROOT_URLCONF` / `PUBLIC_SCHEMA_URLCONF`.

## Lifecycle Checklist

- **Input and output:**
  - *Input:* Django settings defining URL prefixes, dotted URL module paths (or URL pattern lists), root view/path, and template toggle (`ENABLE_PROJECT_TEMPLATES`).
  - *Output:* `urlpatterns` in `core.config.urls` (tenant/default) and `core.config.public_urls` (public schema) resolving core routes (admin, spectacular schema, core APIs, optional core UI templates) plus host-configured routes.
- **Reuse vs new:**
  - Reuse `core/config/urls.py`, `core/config/public_urls.py`, `core/config/api_protected.py` (`resolve_and_build_paths`), and `core/config/settings/base.py`.
  - Extract core's auth UI template routes (`ui-root`, `ui-login`, `ui-signup`, `ui-register`, `ui-forgot-password`) into a reusable module (e.g., `core/config/template_urls.py` or `core/apps/users/template_urls.py`) if needed as the default `TEMPLATE_URLS`.
- **Database:** N/A — URL routing only, no model or schema changes.
- **Caching, async, cron:** N/A — pure URL configuration loaded at Django startup.
- **Failure policy per case:**
  - Misconfigured dotted path or missing required setting: fail fast at URLconf load time (raise `ImportError` / `ImproperlyConfigured`), no silent fallbacks (AGENTS.md rule 7).
  - Unset optional host URL settings (e.g., `API_URLS = None`, `API_PROTECTED_URLS = None`, `ROOT_URL_PATH = None`): only mount when configured (or provide explicit core defaults) so `core` boots cleanly standalone and in `sample_project`.
- **Retries:** N/A.
- **Logging:** N/A (no runtime request logging changes; no PII/secrets).
- **Tenancy:**
  - `ROOT_URLCONF` (`core.config.urls`) serves tenant schemas (and single-tenant mode where `PUBLIC_SCHEMA_URLCONF = None`).
  - `PUBLIC_SCHEMA_URLCONF` (`core.config.public_urls`) serves the `public` schema (`public_admin_site`, `drf_spectacular` schema/docs, `core_public_url_mapping`).
- **Data:** N/A — no fixtures or dev seed JSON.
- **Settings:** Project-wide URL structure settings belong in `core/config/settings/base.py` (since `ROOT_URLCONF` and `PUBLIC_SCHEMA_URLCONF` are project-wide Django settings, not app-specific `app_settings.py`).
- **Libraries vs utils:** N/A — URLconf wiring belongs in `core/config/`.
- **Backup need:** No — no schema migrations or database mutations.
- **Docs impact:** Update `core/tests/utils/test_urls.py` (and `core/templates/Readme.md` / `core/apps/users/Readme.md` if template URL mounting changes).

## Open Points & Recommendations

1. **Exact setting names and defaults in `core/config/settings/base.py`:**
   - Prompt mentions: `API_PATH_NAME`, `API_URLS`, `API_PROTECTED_PATH_NAME`, `API_PROTECTED_URLS`, `ROOT_URL_PATH`, `ENABLE_PROJECT_TEMPLATES`, `API_PATH` (likely `TEMPLATE_PATH`?), `TEMPALATE_URLS` (typo for `TEMPLATE_URLS`).
   - *Recommendation:* Standardize names as:
     - `API_PATH_NAME = "api/"` and `API_URLS = None` (or a default module)
     - `API_PROTECTED_PATH_NAME = "api/protected/"` (or `"api/"`?) and `API_PROTECTED_URLS = None`
     - `ROOT_URL_PATH = "core.apps.users.api.template_views.LoginView"` (resolved via `import_string`, or `None` when disabled)
     - `ENABLE_PROJECT_TEMPLATES = True` (or `False`?), `TEMPLATE_PATH_NAME = ""` (or `TEMPLATE_PATH = ""`), `TEMPLATE_URLS = "core.config.template_urls"`
2. **How `core/config/api_protected.py` (`core_tenant_url_mapping` / `core_public_url_mapping`) fits with `API_URLS` and `API_PROTECTED_URLS`:**
   - Currently `urls.py` mounts `*resolve_and_build_paths(core_tenant_url_mapping)` at `/api/<app>/<version>/` and `public_urls.py` mounts `*resolve_and_build_paths(core_public_url_mapping)`.
   - *Recommendation:* Keep core's own `*resolve_and_build_paths(...)` mounted in `urls.py` and `public_urls.py` so core endpoints (`/api/users/v1/...`, `/api/customers/v1/...`) always work, and mount host `API_URLS` / `API_PROTECTED_URLS` alongside them (or let `API_PROTECTED_URLS` / `API_URLS` default to core's mappings if host overrides are meant to replace or extend).
3. **Tenant (`urls.py`) vs Public (`public_urls.py`) customization:**
   - *Recommendation:* Apply the host-overridable settings (`API_URLS`, `API_PROTECTED_URLS`, `ROOT_URL_PATH`, `TEMPLATE_URLS`) to `core/config/urls.py`, and decide whether `public_urls.py` should share `TEMPLATE_URLS` / `ROOT_URL_PATH` or have separate `PUBLIC_*` settings (e.g. `PUBLIC_API_URLS`).
