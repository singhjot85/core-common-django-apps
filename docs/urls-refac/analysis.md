# URLs Refactoring (`urls-refac`) — Analysis & Decisions

## Goal
Core owns `ROOT_URLCONF` (`core.config.urls.urls`) and `PUBLIC_SCHEMA_URLCONF` (`core.config.urls.public_urls`), defining the top-level URL structure via Django settings so host projects override URL settings instead of replacing root URLconfs.

## Decisions Taken
- **Package layout (`core/config/urls/`):** Consolidated URLconfs into `urls.py` (tenant), `public_urls.py` (public), `template_urls.py` (auth UI routes), and `api/` (`api_path_mapping.py`, `api_urls.py`, `api_public_urls.py`).
- **Explicit `urlpatterns`:** `urls.py` and `public_urls.py` list `urlpatterns` directly rather than using dynamic builder functions. Only `ENABLE_PROJECT_TEMPLATES` is conditional; `ROOT_URL_PATH`, `API_*_PATH`, and `TEMPLATE_URLS` are always mounted and fail fast if misconfigured.
- **Public vs tenant settings:** Separated `API_TENANT_PATH` / `API_PROTECTED_TENANT_PATH` from `API_PUBLIC_PATH` / `API_PROTECTED_PUBLIC_PATH` in `core/config/settings/base.py`. Both `API` and `API_PROTECTED` currently point to the same modules (`# TODO: research protected api's and implement them`), with `API_PROTECTED_PATH_NAME` mounted before `API_PATH_NAME` so `reverse()` continues returning `/api/...`.
- **Simplified mapping & app-level versioning:** Moved `resolve_root_view` and `resolve_and_build_paths` to `core/utils/urls.py`. Removed `prefix` and `version` from `resolve_and_build_paths`, restricting mappings to `(file_path, api_path)` 2-tuples; each app (`users`, `crm`, `tenants`, `invoices`) declares `v1/` in its own `urls.py`.
- **Host reference:** `sample_project` overrides `API_TENANT_PATH` and `API_PROTECTED_TENANT_PATH` in `sample_project/config/settings/local.py` using `resolve_and_build_paths`.

## Lifecycle Summary
- **Database / Caching / Async / Data / Backup:** N/A — startup URL routing only.
- **Docs impact:** Added `core/config/urls/Readme.md` documenting settings and host override patterns.
