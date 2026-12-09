# Tenant Fanout Task Scheduler & Beat Service (`#52`)

## 1. Input and Output
- **Module path:** `core/config/scheduling/` (`AppConfig` name `core.config.scheduling`, label `scheduling`).
- **Installed apps placement (`core/config/settings/base_models.py`):**
  - Add `"django_celery_beat"` to `PUBLIC_ONLY_EXTRA_DEPENDENCIES`.
  - Add `SCHEDULING_APP = "core.config.scheduling"` to `PROJECT_APPS` and `DJANGO_TENANT_PUBLIC_APPS` (public schema only, matching `django_celery_beat` and `tenants`).
  - Add `SCHEDULING_PERIODIC_TASK_CONFIG_MODEL = "scheduling.PeriodicTaskConfig"` (swappable, matching repo convention).
- **Models (`core/config/scheduling/models_abstract.py` + `models.py` + `admin.py`):**
  - `AbstractPeriodicTaskConfig` / `PeriodicTaskConfig`:
    - `periodic_task`: `OneToOneField("django_celery_beat.PeriodicTask", on_delete=CASCADE, related_name="tenant_config")`
    - `tenants`: `ManyToManyField(settings.TENANTS_TENANT_MODEL, blank=True, related_name="periodic_task_configs")`
    - `run_for_all_tenants`: `BooleanField(default=False)`
    - `get_target_tenants(self) -> QuerySet`:
      - Calls `get_tenant_model().objects.provisioned()` (note: repo's `TenantQuerySet.provisioned()` is the active-tenant contract: `is_active=True, is_removed=False, status=TenantStatus.READY.value`; verify whether `active_tenants()` alias should also be added on `TenantQuerySet` or used directly).
      - If `run_for_all_tenants=True`: returns `active_qs` (ignoring explicit `tenants` M2M).
      - Else: returns `active_qs.filter(pk__in=self.tenants.values("pk"))` (empty M2M returns empty queryset).
- **Scheduler (`core/config/scheduling/schedulers.py`):**
  - `TenantDatabaseScheduler(DatabaseScheduler)`:
    - `CELERY_BEAT_SCHEDULER = "core.config.scheduling.schedulers:TenantDatabaseScheduler"` in `core/config/settings/base.py`.
    - Overrides `apply_entry(self, entry: ScheduleEntry, producer: Producer | None = None) -> None`.
    - Looks up `PeriodicTaskConfig` for `entry.model` (if `hasattr(entry, "model")`).
    - **No `PeriodicTaskConfig`:** delegates directly to `super().apply_entry(entry, producer=producer)` (standard Beat behaviour, e.g., `celery.backend_cleanup`).
    - **With `PeriodicTaskConfig`:** resolves `target_tenants = list(config.get_target_tenants().only("id", "schema_name"))`.
      - Empty `target_tenants`: logs and dispatches nothing (returns cleanly; Beat's `tick()` has already reserved/advanced the schedule once).
      - Non-empty `target_tenants`: iterates tenants, builds a shallow copy of `entry.options` with `headers={**existing_headers, "_schema_name": tenant.schema_name}` (never mutating `entry.options`), and publishes each independent task via `apply_async` / `send_task` WITHOUT calling `reserve()` per tenant (or calling a helper that preserves Beat's single-tick reservation & sync lifecycle). Isolates per-tenant publication failures with structured logging (`schedule_name`, `task_name`, `schema_name`).
- **Beat Service & Docker Compose (`sample_project/compose/local/compose.local.yaml`, `scripts/beat-start.sh`):**
  - Uncomment and configure `celerybeat` service in `sample_project/compose/local/compose.local.yaml` using `beat-start.sh` (`celery -A core.config.celery beat --loglevel=info`), depending on `django` (healthy) and `broker` (healthy).
  - Fix `core/config/celery/base.py` `switch_schema_context` bug if needed (lines 74-76 currently return early in `public` without switching to target tenant when `connection.schema_name != public`).

## 2. Reuse vs New
- **Reuse:**
  - `django_celery_beat.schedulers.DatabaseScheduler` & `django_celery_beat.models.PeriodicTask`.
  - `TenantAwareCeleryApp` / `TenantAwareTask` (`core/config/celery/base.py`) with `_schema_name` header propagation.
  - `core.apps.tenants.managers.TenantQuerySet.provisioned()` (and optionally expose `active_tenants()` on `TenantQuerySet` if desired to match issue #52 naming).
  - `BaseModel` (`core/utils/models/base_models/base.py`) or `UUIDModel` + `TimeStampedModel` for `PeriodicTaskConfig`.
  - `sample_project/compose/local/backend/scripts/beat-start.sh` (already exists!).
- **New:**
  - `core/config/scheduling/` (`__init__.py`, `apps.py`, `models_abstract.py`, `models.py`, `schedulers.py`, `admin.py`, `Readme.md`).
  - `core/tests/scheduling/` (or `core/config/scheduling/tests/`) unit & DB tests.
  - `sample_project/db_migrations/scheduling/0001_initial.py`.

## 3. Database
- Public schema only (`DJANGO_TENANT_PUBLIC_APPS`): `django_celery_beat` tables + `scheduling_periodictaskconfig` + M2M table.
- Query per scheduled tick when `PeriodicTaskConfig` exists: 1 query for `PeriodicTaskConfig` (or prefetched via `enabled_models_qs`!) + 1 query for `get_target_tenants()`. No per-tenant N+1 queries.
- Migrations in `sample_project/db_migrations/scheduling/`.

## 4. Caching, Async, Cron
- `celerybeat` service runs a single Beat process in `public` schema, reading schedules from `django_celery_beat` and publishing to Valkey broker.
- `DatabaseScheduler.schedule_changed()` uses `PeriodicTasks.last_update` in DB to detect schedule changes.

## 5. Failure Policy
- Publication failure for one tenant in fan-out: log exception with `entry.name`, `entry.task`, `tenant.schema_name`, and continue publishing remaining tenants so one failure does not abort the entire fan-out.
- Missing `PeriodicTaskConfig`: standard Beat behaviour (no error).
- Invalid `_schema_name` on worker side (`switch_schema_context`): `Tenant.DoesNotExist` raises/fails closed.

## 6. Retries
- Consuming tasks own their own retry policy (`TenantAwareTask`). Beat itself does not retry failed broker publications beyond Celery's `apply_async` / `send_task` behaviour.

## 7. Logging
- Structured logging via module `LOGGER = logging.getLogger(__name__)`:
  - `INFO`: fan-out dispatch summary (`schedule`, `task`, `tenant_count`) or empty target skip.
  - `DEBUG`: per-tenant publish (`schedule`, `task`, `schema_name`, `task_id`).
  - `EXCEPTION`/`ERROR`: per-tenant publish failure (`schedule`, `task`, `schema_name`).
  - No PII or secrets.

## 8. Tenancy
- `scheduling` + `django_celery_beat` live in `public` schema (`DJANGO_TENANT_PUBLIC_APPS`).
- Target tenants resolved from `public` via `Tenant.objects.provisioned()`.
- `_schema_name` passed explicitly in Celery task `headers` on every fan-out dispatch.
- Never mutate `entry.options` in place.

## 9. Data
- Seeders/fixtures for `PeriodicTask` / `PeriodicTaskConfig` are optional/out of scope unless needed; standard Django admin (`PeriodicTaskConfigInline` on `PeriodicTaskAdmin` + `PeriodicTaskConfigAdmin`) allows creating/editing configs.

## 10. Settings
- `core/config/settings/base.py`: `CELERY_BEAT_SCHEDULER = "core.config.scheduling.schedulers:TenantDatabaseScheduler"`
- `core/config/settings/base_models.py`: `SCHEDULING_APP`, `SCHEDULING_PERIODIC_TASK_CONFIG_MODEL`, `django_celery_beat` in `PUBLIC_ONLY_EXTRA_DEPENDENCIES`.
- `sample_project/config/settings/local.py` & `test.py`: `MIGRATION_MODULES["scheduling"] = f"{PROJECT_MIGRATION_PATH}.scheduling"`.

## 11. Libraries vs Utils
- Located at `core/config/scheduling/` per issue #52 specification (`Library name / module path: core.config.scheduling`), using `get_tenant_model()` (not direct `core.apps.tenants` concrete imports).

## 12. Backup Need
- **Yes**, run `make db-dump` before generating/applying migrations (`django_celery_beat` + `scheduling`).

## 13. Docs Impact
- Create `core/config/scheduling/Readme.md`.
- Update `core/config/logging/Readme.md` or `core/config/Readme.md` if applicable.
