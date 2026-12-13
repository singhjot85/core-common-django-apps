# Static Content Delivery & Tenant Branding Assets — Analysis

## 1. Goal & Scope
Serve all static assets (`/static/`), committed default images (`/defaults/`), and public tenant branding uploads (`/branding/`) through Nginx as the sole public entrypoint, while keeping private uploads (`CustomerIdentification.document`, `OrganizationAssets.asset`, etc.) isolated on private storage (`STORAGES["default"]`) outside public Nginx routes and public buckets.

---

## 2. Phase 1 Analysis (per `backend-feature-lifecycle`)

- **Input and output:**
  - *Inputs:*
    1. Committed default assets under `assets/defaults/` (logos, favicons, hero images).
    2. Tenant branding asset uploads via Django Admin (`TenantBrandingAssetInline`) or fixture seeder (`set_file()`), keyed by `(branding, slot)`.
    3. View/viewset declaration of needed slots (`branding_assets`) and optional `branding_asset_fallbacks`.
  - *Outputs:*
    1. Collected static files in `STATIC_ROOT` served by Nginx at `/static/`.
    2. Public branding files stored in `STORAGES["public_branding"]` (local filesystem mount in dev; public bucket/CDN or RO disk in prod) with DB storing only the file key.
    3. `CoreTemplateContextMixin.get_branding_context()` returning only the requested `<slot>_url` keys for the active tenant (plus `TenantBrandingSerializer` exposing `assets`).
- **Reuse vs new:**
  - *Reuse:*
    - `core/utils/jinja2/globals/urls.py` (`static` already wraps `django.templatetags.static.static`, so `ManifestStaticFilesStorage` works without template syntax changes).
    - `core/apps/tenants/models_abstract.py` (`AbstractTenantBranding` as the `OneToOneField` aggregate per tenant).
    - `core/libraries/seeder/fields.py` (`set_<field_name>` hook for loading files from disk in fixture seeders).
    - `core/utils/views/template.py` (`CoreTemplateContextMixin.get_branding_context()`).
  - *New:*
    - `AbstractTenantBrandingAsset` (swappable model in `tenants`: `TENANTS_BRANDING_ASSET_MODEL`) with `branding` FK -> `TENANTS_BRANDING_MODEL`, `slot` (`CharField` choices), `file` (`FileField`/`ImageField` on `public_branding` storage with cache-busting `upload_to`).
    - Fixture seeder (`is_fixture=True`) for default branding assets in `core/apps/tenants/fixtures/`.
    - `nginx` service & config in `sample_project/compose/local/`.
    - `.dockerignore` at repo root.
- **Database:**
  - New table for `TenantBrandingAsset` in the `public` schema (`tenants` is in `SHARED_APPS` / `PUBLIC_ONLY`).
  - `UniqueConstraint(fields=["branding", "slot"], name=...)` enforcing one override per tenant and asset slot.
  - Expected queries: 1 filtered query per template request when `branding_assets` is non-empty: `TenantBrandingAsset.available_objects.filter(branding__tenant=tenant, slot__in=self.branding_assets).only("slot", "file")`. Low row volume (handful of slots per tenant).
- **Caching, async, cron:**
  - *Browser/CDN caching:* Hashed `/static/` (`ManifestStaticFilesStorage` in prod) and unique-key `/branding/` files served with long-lived `Cache-Control: public, max-age=31536000, immutable`.
  - *App caching:* Optional short/per-tenant cache on resolved branding asset URLs, invalidated on `TenantBrandingAsset` save/delete. No Celery task or cron needed.
- **Failure policy per case:**
  - Missing `STATIC_ROOT` / misconfigured storage alias: fail fast (`ImproperlyConfigured` / Django startup error).
  - Missing `TenantBrandingAsset` row for a slot: fall back to `view.branding_asset_fallbacks.get(slot)` (if provided) or `None` (template omits optional `<img>`/`<link>`).
  - Missing source file during fixture seeder `set_file()`: raise `SeederDataLoaderException` (fail fast, do not silently create empty records).
  - Private media accessed via public Nginx paths: 404 (directory not mounted in Nginx).
- **Retries:** N/A (synchronous DB lookup / static file serving; no external API calls on request thread).
- **Logging:** Log branding resolution/seeder errors with `tenant_id` / `schema_name` and `slot`; never log secrets or PII.
- **Tenancy:**
  - `TenantBranding` and `TenantBrandingAsset` live in `public` schema (`core.apps.tenants`), linked to `Tenants`.
  - Requests resolve `request.tenant` via `TenantMainMiddleware`; `get_branding_context()` filters strictly by `branding__tenant=request.tenant` (no cross-tenant leakage).
- **Data:**
  - Production fixture (`is_fixture=True`) in `core/apps/tenants/fixtures/` seeding default branding assets from `assets/defaults/` via `set_file()`.
  - No dev-only seed JSON needed for default assets.
- **Settings:**
  - `SERVE_MEDIA_IN_DEBUG = False` (project-level flag in `core/config/settings/base.py`, gating `static(settings.MEDIA_URL, ...)` in `urls.py` / `public_urls.py`).
  - `STATIC_ROOT` in `base.py` (env-overridable) + `STATICFILES_DIRS` explicitly including `CORE_BASE_DIR / "static"`.
  - `STORAGES["public_branding"]` in `base.py`, `local.py`, and `production.py` (separate from `STORAGES["default"]` private media).
  - No per-slot default asset URL settings in `settings.py`.
- **Libraries vs utils:**
  - Branding models/seeder/storage getter belong in `core/apps/tenants/`.
  - `CoreTemplateContextMixin` remains in `core/utils/views/template.py`.
- **Backup need:** Yes — adding `TenantBrandingAsset` requires a migration in `sample_project/db_migrations/tenants/` and running `make db-dump` before `make m`.
- **Docs impact:**
  - `core/apps/tenants/Readme.md` (new `TenantBrandingAsset` model, swappable key, fixture seeder, serializer updates).
  - `core/templates/Readme.md` (if template context keys / favicon support change).

---

## 3. Implementation Phases (1 commit per phase per `vcs-workflow`)

1. **Phase 1 — Settings, `collectstatic`, and `.dockerignore`/`.gitignore`:**
   - `STATIC_ROOT`, `STATICFILES_DIRS` (`CORE_BASE_DIR / "static"`), `STORAGES["public_branding"]`, `SERVE_MEDIA_IN_DEBUG = False` in `base.py`/`local.py`/`production.py` + `urls.py`/`public_urls.py`.
   - `.dockerignore`, `.gitignore`, `Makefile` / `scripts/common.mk` `collectstatic` target.
2. **Phase 2 — Local Nginx + Compose (`sample_project/compose/local/`):**
   - `nginx` service, `nginx.conf` serving `/static/`, `/branding/`, `/defaults/` read-only, proxying app/API to `django:8000`, keeping private `media/` unmounted.
3. **Phase 3 — `TenantBrandingAsset` model, factory, admin, and migration:**
   - `AbstractTenantBrandingAsset`, `TENANTS_BRANDING_ASSET_MODEL`, `get_tenant_branding_asset_model()`, `TenantBrandingAssetFactory`, `TenantBrandingAssetInline` on `TenantBrandingAdmin`, `make db-dump` + `make mm APP_LABEL=tenants` + `make m`.
4. **Phase 4 — Fixture seeder, view/template integration, tests & docs:**
   - Default assets under `assets/defaults/` + fixture seeder with `set_file()`.
   - `CoreTemplateContextMixin.get_branding_context()` (`branding_assets` + `branding_asset_fallbacks`), `TenantBrandingSerializer`, `auth_view.jinja` favicon.
   - Tests (defaults, tenant isolation, URL rotation on replacement, private media non-exposure) + `Readme.md` updates.

---

## 4. Open Points
- None blocking; ready for Phase 1 implementation upon approval.
