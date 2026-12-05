# Core URL Configuration (`core.config.urls`)

## Purpose
Core owns `ROOT_URLCONF` (`core.config.urls.urls`) and `PUBLIC_SCHEMA_URLCONF` (`core.config.urls.public_urls`) and defines the top-level URL layout via Django settings. Host projects override those settings to plug in their own views and APIs instead of re-implementing `ROOT_URLCONF` or `PUBLIC_SCHEMA_URLCONF`.

## Layout

| Module | Role |
| :--- | :--- |
| [`urls.py`](./urls.py) | Tenant-schema `ROOT_URLCONF` (`ui-root`, `docs`, `private_admin_site`, tenant APIs, optional templates) |
| [`public_urls.py`](./public_urls.py) | Public-schema `PUBLIC_SCHEMA_URLCONF` (`ui-root`, `docs`, `public_admin_site`, public APIs, optional templates) |
| [`docs.py`](./docs.py) | OpenAPI schema, Swagger UI, and ReDoc routes (`schema`, `swagger`, `redoc`) |
| [`template_urls.py`](./template_urls.py) | Default auth UI routes (`ui-login`, `ui-signup`, `ui-register`, `ui-forgot-password`, `ui-logout`, `set-language`) |
| [`api/api_path_mapping.py`](./api/api_path_mapping.py) | Core `(file_path, api_path)` tuples (`core_tenant_url_mapping`, `core_public_url_mapping`) |
| [`api/api_urls.py`](./api/api_urls.py) | Default tenant API `urlpatterns` built with `resolve_and_build_paths` |
| [`api/api_public_urls.py`](./api/api_public_urls.py) | Default public API `urlpatterns` built with `resolve_and_build_paths` |

Route-building helpers (`resolve_root_view`, `resolve_and_build_paths`) live in [`core/utils/urls.py`](../../utils/urls.py).

## Settings (`core/config/settings/base.py`)

| Setting | Default | Purpose |
| :--- | :--- | :--- |
| `ROOT_URLCONF` | `"core.config.urls.urls"` | Tenant/default URLconf (do not override in host) |
| `PUBLIC_SCHEMA_URLCONF` | `"core.config.urls.public_urls"` | Public-schema URLconf (`None` in `single_tenant.py`) |
| `ROOT_URL_PATH` | `"core.apps.users.api.template_views.LoginView"` | View (dotted path or callable) mounted at `""` (`ui-root`) |
| `API_PATH_NAME` | `"api/"` | Mount prefix for `API_TENANT_PATH` / `API_PUBLIC_PATH` |
| `API_PROTECTED_PATH_NAME` | `"api/protected/"` | Mount prefix for `API_PROTECTED_TENANT_PATH` / `API_PROTECTED_PUBLIC_PATH` |
| `API_TENANT_PATH` | `"core.config.urls.api.api_urls"` | Tenant API `urlpatterns` module |
| `API_PROTECTED_TENANT_PATH` | `"core.config.urls.api.api_urls"` | Tenant protected API `urlpatterns` module (`TODO`: split protected APIs) |
| `API_PUBLIC_PATH` | `"core.config.urls.api.api_public_urls"` | Public-schema API `urlpatterns` module |
| `API_PROTECTED_PUBLIC_PATH` | `"core.config.urls.api.api_public_urls"` | Public-schema protected API `urlpatterns` module (`TODO`) |
| `ENABLE_PROJECT_TEMPLATES` | `True` | Toggles mounting `TEMPLATE_URLS` at `TEMPLATE_PATH_NAME` |
| `TEMPLATE_PATH_NAME` | `""` | Mount prefix for `TEMPLATE_URLS` |
| `TEMPLATE_URLS` | `"core.config.urls.template_urls"` | UI template `urlpatterns` module |
| `DOCS_PATH_NAME` | `"schema/"` | Mount prefix for OpenAPI schema, Swagger UI, and ReDoc |
| `DOCS_PATH` | `"core.config.urls.docs"` | OpenAPI schema & docs `urlpatterns` module |

## How Host Projects Override URLs

1. **Extend core APIs (standard pattern):** Create `config/api_urls.py` in the host project, combine `core_tenant_url_mapping` with host `(file_path, api_path)` tuples, and build `urlpatterns` with `resolve_and_build_paths`:

   ```python
   from core.config.urls.api.api_path_mapping import core_tenant_url_mapping
   from core.utils.urls import resolve_and_build_paths

   host_api_mapping = (*core_tenant_url_mapping, ("my_project.apps.rides.urls", "rides"))
   urlpatterns = resolve_and_build_paths(host_api_mapping)
   ```

   Then point `API_TENANT_PATH = "my_project.config.api_urls"` in host settings (see `sample_project/config/api_urls.py` and `sample_project/config/settings/local.py`). Do the same for `API_PUBLIC_PATH` / `API_PROTECTED_*` if needed.
2. **App-level API versioning:** `resolve_and_build_paths` takes `(file_path, api_path)` only; each app's `urls.py` declares its own version prefix (e.g. `path("v1/", include(...))`).
3. **Root & template UI:** Override `ROOT_URL_PATH` for the landing view at `""`, override `TEMPLATE_URLS` / `TEMPLATE_PATH_NAME` for custom UI pages, or set `ENABLE_PROJECT_TEMPLATES = False` for API-only hosts.

## Gotchas
- **Protected API ordering:** `API_PROTECTED_PATH_NAME` is listed before `API_PATH_NAME` in `urls.py` and `public_urls.py` while both share the same default module so Django `reverse()` resolves `/api/...` instead of `/api/protected/...`.
- **Fail-fast mounts:** Only `ENABLE_PROJECT_TEMPLATES` is conditional. All other URL settings must resolve to valid modules or views at startup.
