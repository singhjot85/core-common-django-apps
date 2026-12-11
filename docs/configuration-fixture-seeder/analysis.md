# Configuration Fixture Seeder & Autodiscovery Cleanup — Analysis

## Summary
Accessing `Configuration` descriptors (e.g., `app_settings.max_document_upload_size` during KYC document upload) raises `ImproperlyConfigured: Cannot find any configuration for: crm_configuration` because no production fixture seeder exists for `Configuration`, and `Configuration.autodiscovery` previously attempted partial `ConfigurationModel.set_config(...)` writes per descriptor at import time (which fails when apps are not ready and overwrites sibling keys sharing the same `interface_type`).

## Analysis

- **Input and output:**
  - Input: `fixtures/configuration/*.json` files across `INSTALLED_APPS` (already present: `core/apps/crm/fixtures/configuration/crm_configuration.json` and `core/apps/users/fixtures/configuration/users_template_label.json`).
  - Output: Idempotent `Configuration` rows seeded once per schema (`GetorCreateObject` on `interface_type`, preserving user/admin edits).
- **Reuse vs new:**
  - Reuse `BaseSeeder`, `FileBasedLoader(..., is_fixture=True)`, and `GetorCreateObject` from `core.libraries.seeder` (same pattern as `PeriodicTaskSeeder` in `core/apps/scheduling/fixtures/seeder.py`).
  - New: `ConfigurationSeeder` in `core/apps/crm/fixtures/seeder.py` (or `core/apps/tenants/fixtures/seeder.py` — see open point below) so `seed_fixtures` autodiscovers it without coupling `swappable_settings` to `seeder`.
- **Database:** No schema or migration changes (`Configuration` model already exists). `GetorCreateObject` queries `Configuration` by `interface_type` once per fixture entry per schema.
- **Caching, async, cron:** None needed. `Configuration.get_configuration()` already populates cache on read.
- **Failure policy:**
  - `Configuration.autodiscovery()` validates `raw_value` locally (`self.validate(raw_value)`) and raises `AppSettingException` / `InvalidTypeError` on invalid defaults; no DB writes at startup.
  - `ConfigurationSeeder` runs inside `SeedFixtures`'s atomic transaction; invalid fixture payloads fail fast.
- **Logging:** Standard `SeederRunner` info/error logs per seeder and schema (no PII/secrets).
- **Tenancy:** `Configuration` (`swappable_settings`) is installed in both `public` and tenant schemas (`SHARED_APPS` and `TENANT_APPS`).
  - `ConfigurationSeeder` targets both `TENANT_TYPE_PUBLIC` and `TENANT_TYPE_ORGANIZATION` schemas so `users_template_label` (used in public & tenant) and `crm_configuration` (used in tenant) are both seeded.
- **Data:** Production fixtures (`is_fixture=True`), using existing `fixtures/configuration/*.json`.
- **Settings:** No new settings.
- **Libraries vs utils:** `ConfigurationSeeder` lives in an app's `fixtures/seeder.py` (not in `core/libraries/swappable_settings`) to avoid coupling `swappable_settings` and `seeder`.
- **Backup need:** `make db-dump` before running `make setup` / `seed_fixtures` against a local DB; unit/integration tests run against `pytest_db`.
- **Docs impact:** Update `core/libraries/swappable_settings/Readme.md` (remove `set_config` / DB-write autodiscovery claims if any) and `core/apps/crm/Readme.md` (or whichever app hosts `ConfigurationSeeder`).

## Open Points & Recommendations
1. **Where to place `ConfigurationSeeder`?**
   - *Recommendation:* Place `ConfigurationSeeder` in `core/apps/users/fixtures/seeder.py` (or `core/apps/tenants/fixtures/seeder.py`), since `users` and `tenants` are in `SHARED_APPS` (and `users` is in both `public` and `organization` schemas, and already has `core/apps/users/fixtures/configuration/users_template_label.json`). `FileBasedLoader(dir_name="configuration", load_method=FileBasedLoader.LOAD_INDIVIDUAL, is_fixture=True)` automatically scans `fixtures/configuration/` across all `INSTALLED_APPS` (including `crm`).
2. **Scope of `ConfigurationSeeder` schemas:**
   - *Recommendation:* Set `schemas = [getattr(settings, "TENANT_TYPE_PUBLIC", "public"), getattr(settings, "TENANT_TYPE_ORGANIZATION", "organization")]` so both `public` and all organization tenant schemas receive the `Configuration` fixtures via `GetorCreateObject(model=Configuration, lookup_fields=["interface_type"], default_fields=["name", "details"])`.
3. **Removing `AbstractConfiguration.set_config`:**
   - *Recommendation:* Remove `set_config` from `AbstractConfiguration` (`core/libraries/swappable_settings/models_abstract.py`) and remove the DB call from `Configuration.autodiscovery()` (`core/libraries/swappable_settings/types/configurations.py`), keeping only `self.validate(self.get_raw_value(instance))`.
