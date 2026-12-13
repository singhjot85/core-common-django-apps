# Fixture Management Admin Page — Analysis

## Input and output
- **GET** `fixture_management(request, *, site)` (mounted at `fixture-management/` on both `public_admin` and `private_admin`):
  - Superuser-only (`PermissionDenied` if `not request.user.is_superuser`).
  - Scans available JSON files for:
    - **Production fixtures** (always): `<app>/fixtures/<dir_name>/*.json` across `INSTALLED_APPS`, `core/libraries/*`, and overridden core apps in `settings.APP_OVERRIDE_MAP`.
    - **Development data** (only when `settings.DEBUG` is `True`): `<dir_name>/*.json` under `settings.DEV_SETUP_DIR` (and `<app>/setup/<dir_name>/*.json` if present).
  - Groups discovered files by `<dir_name>/<filename>` with all available source options (`core` vs `host-repo`, plus relative path).
  - Renders `seeder/fixture_management.html`.
- **POST** `fixture_management(request, *, site)`:
  - Superuser-only. Accepts JSON payload `{"items": [{"category": "fixture" | "development", "key": "<dir_name>/<filename>", "source": "<source_id>"}]}`.
  - Validates each `(category, key, source)` against the server-side discovered catalog (rejects unknown paths/sources; rejects `development` when `not settings.DEBUG`).
  - Loads each selected file through the matching registered `BaseSeeder` (`fixture_registry` or `seeder_registry`) and returns JSON `{"status": "ok", "loaded": [...], "message": "..."}` (or `400` with `{"status": "error", "message": "..."}` on validation/seeder failure).

## Reuse vs new
- **Reuse:**
  - `core/libraries/seeder/views.py`, `admin.py`, `recievers.py` (URL wiring and `FixtureManagementAction` already exist).
  - `autodiscover_fixtures()`, `auto_discover_seeders()`, `fixture_registry`, `seeder_registry`, `SeederRunner` schema resolution (`get_tenant_schemas()`, `core_schema_context()`), `FileBasedFixtureLoader._resolve_package_dir()`.
  - `core/static/core/css/variables.css` and Django admin CSS custom properties (`--body-bg`, `--hairline-color`, etc.) for light/dark theme parity.
- **New:**
  - Discovery and targeted-load helper functions in `core/libraries/seeder/` (e.g. `services.py` or inside `views.py` — keep minimal per `ponytail`).
  - `core/libraries/seeder/static/seeder/css/fixture_management.css` and `core/libraries/seeder/static/seeder/js/fixture_management.js` (no inline JS or hardcoded colors).

## Database
- No schema/model changes.
- Loading executes `seeder.run(data=...)` inside `transaction.atomic()` per schema.

## Caching, async, cron
- N/A: synchronous admin-triggered load of local JSON fixture files (no external network I/O).

## Failure policy per case
- Non-superuser: `raise PermissionDenied` (403).
- `category == "development"` when `not settings.DEBUG`: return 403/400 error.
- Unknown `key` or `source` (not in discovered catalog): return `400` JSON error (prevents path traversal).
- No registered seeder matching `dir_name`, or `SeederException` / invalid JSON during load: roll back atomic transaction and return `400`/`500` JSON error with safe message.

## Retries
- N/A: manual admin action; idempotent seeders (`GetorCreateObject` / `UpdateOrCreateObject`) can be re-run safely.

## Logging
- `LOGGER.info` on fixture load start/completion with `user_id`, `schema_name`, `key`, and `source` (no PII/secrets).
- `LOGGER.error` on load failure.

## Tenancy
- `public_admin`: public-scoped seeders run in `public`; tenant-scoped seeders run across all active provisioned tenant schemas (via `SeederRunner.get_tenant_schemas()`).
- `private_admin`: tenant-scoped seeders run in the active request schema (`connection.schema_name`); public-scoped seeders run in `public`.

## Data
- No new fixture or seed JSON files added; consumes existing fixture and dev setup files.

## Settings
- Reads `settings.DEBUG`, `settings.DEV_SETUP_DIR`, `settings.APP_OVERRIDE_MAP`, `settings.TENANT_TYPE_PUBLIC`, `settings.TENANT_TYPE_ORGANIZATION`, `settings.CORE_BASE_DIR`.

## Libraries vs utils
- Lives in `core/libraries/seeder/` where `views.py`, `admin.py`, and `templates/seeder/fixture_management.html` already live.

## Backup need
- No migrations. Loading fixtures in tests uses pytest's transactional DB; no `make db-dump` needed for code implementation.

## Docs impact
- Update `core/libraries/seeder/Readme.md` ("Admin page" section currently says it renders "Hello world").
