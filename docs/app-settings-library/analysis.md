# Move `app_settings` to `core/libraries/app_settings` + Schema Validation, `LazyDynamicChoices`, & `ErrorCodes`

## Analysis

- **Input and output:**
  - Move `core/utils/app_settings/` -> `core/libraries/app_settings/` (`__init__.py`, `base.py`, `types.py`, `choices.py`, `error_codes.py`, `exceptions.py` or `core/exceptions.py`, `tests/`, `Readme.md`), removing `core/utils/app_settings/` and updating all callers.
  - **JSON Schema & Validators:** Add `django-jsonform` to `pyproject.toml`. `Configuration(default, interface_type, data_type, help_text="", requires_validation=False, schema=None)` validates `default` and `raw_value` against `schema` at startup when `requires_validation=True`.
  - **`LazyDynamicChoices`:** Expose `LazyDynamicChoices` (refactored from `core/utils/lazy_objects.py`) and singleton `InterfaceTypeChoices` from `core.libraries.app_settings.choices`. `BaseSettings.load_interface_types()` discovers `interface_types.py` in each app package and contributes every `TextChoices` subclass to `InterfaceTypeChoices`.
  - **`ErrorCodes`:** Expose `ErrorDefinition(display_msg="", tech_msg="")`, `ErrorCodes`, `LazyErrorCodes(LazyObject)`, and singleton `error_codes` (with `.contribute(...)`) in `core.libraries.app_settings.error_codes`. `BaseSettings.load_error_codes()` discovers `error_codes.py` in each app package and contributes `ErrorCodes` subclasses to `error_codes`.
  - **`CoreException`:** In `core/exceptions.py` (or `core.libraries.app_settings.exceptions` re-exported in `core/exceptions.py`), `CoreException(error_def)` formats `"{code} - {display_msg}"` and stores `error_code`, `display_msg`, and `tech_msg` for `api_exception_handler` / Sentry logging.
- **Reuse vs new:**
  - Reuses `core/utils/app_settings/` descriptors (`BaseDescriptor`, `Settings`, `Constance`, `Configuration`, `BaseSettings`), `core/utils/lazy_objects.py` (`LazyDynamicChoiceTypes`, `TupleEnum`), `core/utils/file_handling.py`, and `core/config/api_exception_handler.py`.
  - New: `django-jsonform` integration, `ErrorDefinition` / `ErrorCodes` / `LazyErrorCodes`, `CoreException`, and a dependency-inversion hook for DB-backed `Configuration` resolution.
- **Database:** No new models or migrations in `core/libraries/app_settings/`. `core/apps/configurations` retains `Configuration`, `ConfigurationSchema`, and `TenantConfiguration` (optionally using `django_jsonform` widget in `admin.py` without altering DB column types/migrations).
- **Caching, async, cron:** N/A (startup validation and lazy descriptor resolution only).
- **Failure policy per case:**
  - `requires_validation=True` with missing/non-dict `schema`: raise `AppSettingException` immediately in `Configuration.__init__`.
  - Value fails JSON Schema validation at startup: raise `AppSettingException` / `ValidationError` (fail fast).
  - DB `Configuration` backend not registered when `Configuration.resolve()` is called: raise `AppSettingException` (fail fast; `autodiscovery` logs warning if DB is unmigrated).
  - `CoreException` in DRF views: `api_exception_handler` logs `tech_msg` (never exposing `tech_msg` to client) and returns `{"detail": str(exc), "code": exc.error_code}`.
- **Retries:** N/A.
- **Logging:** Warning on skipped `Configuration` autodiscovery (e.g. before migrations); error/warning in `api_exception_handler` with `exc.tech_msg` (never PII/secrets).
- **Tenancy:** Library is schema-agnostic; DB `Configuration` backend (in `core.apps.configurations`) handles tenant schema-scoped caching/queries.
- **Data:** N/A (no new fixtures or seeders).
- **Settings:** Optional backend hook / `ConfigurationsConfig.ready()` registration; `django_jsonform` added to `INSTALLED_APPS` if using admin widget.
- **Libraries vs utils:** Moves `app_settings` (and `LazyDynamicChoices`) from `core/utils/` to `core/libraries/app_settings/` with **zero** `core.apps.*` imports inside `core/libraries/app_settings/` (per `core/libraries/Readme.md`).
- **Backup need:** No — no migrations or data mutations.
- **Docs impact:** `core/libraries/Readme.md`, `core/libraries/app_settings/Readme.md`, `core/utils/Readme.md`, `core/apps/configurations/Readme.md`, `core/config/Readme.md` (or `api_exception_handler`), and `AGENTS.md` (note migration completed).

## Approved Decisions (Path 2)

1. **Configuration & ConfigurationSchema extraction:** Move `AbstractConfiguration`, `AbstractConfigurationSchema`, `Configuration`, `ConfigurationSchema`, their admin (`JSONFormWidget`), and factories into `core/libraries/app_settings/` as a Django app (`label = "app_settings"`, `APP_SETTINGS_CONFIGURATION_MODEL = "app_settings.Configuration"`, `APP_SETTINGS_CONFIGURATION_SCHEMA_MODEL = "app_settings.ConfigurationSchema"`). Keep `TenantConfiguration`, seeders, fixtures, and management commands in `core.apps.configurations`.
2. **Backup & migrations:** Run `make db-dump` before `make mm` / `make m` / `make ms` for `app_settings` and `configurations`.
3. **Legacy cleanup:** Remove `core/utils/app_settings/` and `core/utils/lazy_objects.py` after updating all callers (no shims).
4. **JSON Schema & `django-jsonform`:** Add `django-jsonform` to `pyproject.toml` and `SHARED_EXTRA_DEPENDENCIES`. Add `requires_validation: bool = False` and `schema: dict | None = None` to `Configuration` descriptor; validate at startup when `requires_validation=True`.
5. **`CoreException` & `api_exception_handler`:** Default `status_code=400` on `CoreException(error_def, status_code=400)`, format `"{code} - {display_msg}"`, store `tech_msg`, and log `tech_msg` in `api_exception_handler`.

6. **Complete `configurations` removal & seeder refactor:** Removed `core/apps/configurations/` (`TenantConfiguration` dropped, `USE_DB_TEMPLATE_LABELS` moved to project settings, `DefaultConfigurationInterfaceTypeChoices` entries moved to each app's `interface_types.py`). Added `SeederConfig` (`core.libraries.seeder`), `DEV_SETUP_DIR` (moved `core/setup/` → `sample_project/setup/seeders.py`), `FileBasedFixtureLoader` (`is_fixture=True`), and unified management commands `seed_fixtures` and `seed_development_data`.
7. **Deferred DB state:** DB backup taken at `/backups/all_databases_20261208_155927.sql`; DB migrations/teardown deferred until after the refactor is finalized.
