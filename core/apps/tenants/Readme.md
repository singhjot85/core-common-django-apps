# Core App: Tenants (`core.apps.tenants`)

Location: [`core/apps/tenants/`](./__init__.py)

## Overview

The `tenants` app manages multi-tenant schemas for PostgreSQL via `django-tenants`. It provides asynchronous schema provisioning through Celery, tenant domain mapping, contact metadata, branding configurations, and read-only REST endpoints.

## Schema Provisioning Lifecycle

```
Tenant Saved
    │
    ├── Generates unique `public_id` (e.g. Tenant-{label}-{uuid})
    └── Enqueues `provision_tenant_schema` via `queue_task(on_commit=True)`
            │
            ├── 1. Creates PostgreSQL schema if not exists
            ├── 2. Runs schema migrations
            └── 3. Updates TenantStatus: PROVISIONING -> READY (or FAILED)
```

## Key Models ([`models_abstract.py`](./models_abstract.py))

- **[`AbstractTenants`](./models_abstract.py#L16-L73)**:
  - Extends `TenantMixin`, [`BaseModel`](../../utils/models/model_bases.py#L89-L120), and `StatusModel`.
  - `auto_create_schema = False`: Defers schema creation from HTTP requests to background tasks.
  - `status`: Tracks tenant provisioning state using [`TenantStatus`](./constants.py#L5-L13) (`PROVISIONING`, `READY`, `FAILED`).
- **[`AbstractDomain`](./models_abstract.py#L75-L87)**: Tenant domain routing model subclassing `DomainMixin`.
- **[`AbstractTenantContactInfo`](./models_abstract.py#L89-L118)**: Structured contact information ([`TenantContactInfoChoices`](./constants.py#L15-L23): `EMAIL`, `ADDRESS`, `PHONE`).
- **[`AbstractTenantBranding`](./models_abstract.py)**: One-to-one tenant branding and customization store.
- **[`AbstractTenantBrandingAsset`](./models_abstract.py)**: Per-slot public branding asset (`brand_logo`, `favicon`, `auth_hero`, extensible via [`BrandingAssetSlotChoices`](./constants.py)) stored on `STORAGES["public_branding"]` with unique keys per upload.

### Swappable Concrete Models ([`models.py`](./models.py))

- [`Tenants`](./models.py#L4-L12) (`TENANTS_TENANT_MODEL`)
- [`Domain`](./models.py#L14-L22) (`TENANTS_DOMAIN_MODEL`)
- [`TenantContactInfo`](./models.py#L24-L32) (`TENANTS_CONTACT_INFO_MODEL`)
- [`TenantBranding`](./models.py#L34-L42) (`TENANTS_BRANDING_MODEL`)
- [`TenantBrandingAsset`](./models.py) (`TENANTS_BRANDING_ASSET_MODEL`)

## Settings & Fixtures

- [`TenantsSettings`](./app_settings.py) (`CORE_TENANTS_SETTINGS`): `SEED_FIXTURES_ON_PROVISION` (`bool`, default `True`), `ALLOWED_BRANDING_ASSET_EXTENSIONS` (`list[str]`, default `[".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico"]`).
- [`TenantBrandingFixtureSeeder`](./fixtures/seeder.py): `is_fixture=True` seeder loading default branding (`details` + related [`TenantBrandingAssetFixtureSeeder`](./fixtures/seeder.py) assets from `assets/defaults/` via `set_file()`).

## Tasks & API

- **[`provision_tenant_schema()`](./tasks.py#L16-L48)**: Shared Celery task for background database schema creation and migration execution.
- **[`TenantBrandingViewSet`](./api/views.py#L9-L24)**: Read-only API endpoint for retrieving branding data by `tenant__label` (e.g. `/api/branding/<tenant_name>/`). `list` action is disabled.
- **Serializers ([`api/serializers.py`](./api/serializers.py))**: [`TenantSerializer`](./api/serializers.py#L12-L21), [`TenantContactInfoSerializer`](./api/serializers.py#L5-L10), and [`TenantBrandingSerializer`](./api/serializers.py#L23-L30).
- **Router ([`urls.py`](./urls.py))**: Exports `tenants_router`.

## Admin site context

For a non-public tenant request, the [tenant admin context receiver](./signals.py) uses `request.tenant` to set `site_title` to the schema name and `site_header` to the tenant label. A blank label uses the schema name for the header. The context also includes `tenant`, `tenant_schema_name`, `tenant_label`, `tenant_public_id`, and `tenant_type`.

Public and tenantless requests keep the site's defaults. Hosts can override these values through the [admin context signal](../../libraries/admin_settings/Readme.md#customize-admin-site-context).
