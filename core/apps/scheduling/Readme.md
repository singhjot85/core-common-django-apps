# Scheduling (`core.apps.scheduling`)

Shared infrastructure for registering and coordinating periodic and asynchronous work in a multi-tenant deployment using Celery, Celery Beat, PostgreSQL, and `django-tenants`.

## Purpose & Boundary

- Owns *when* a periodic entry is triggered, *which* provisioned tenant schemas receive work, and explicit `_schema_name` propagation across the Celery broker boundary (`core.apps.scheduling.celery`).
- Does **not** own domain business rules, policy evaluation, task FSMs/retries, or execution lifecycles of consuming libraries (such as Sentinel).
- Celery Beat is a scheduler, not an executor: Beat evaluates due schedules in PostgreSQL, publishes messages to the broker, and does not wait for completion or guarantee exactly-once delivery (consumers must be idempotent).

## Architecture

- **Celery App (`core.apps.scheduling.celery`):** `TenantAwareCeleryApp` and `TenantAwareTask` automatically inject `_schema_name` headers on publish and switch/restore database schema context via `task_prerun` / `task_postrun` signals (`tenant_aware.py`).
- **Task queueing (`core.apps.scheduling.utils`):** `TaskConfig` holds queue defaults. Callers can supply a config and per-call overrides. Task body arguments stay separate from Celery options.
- **Beat Scheduler (`core.apps.scheduling.beat.database_scheduler`):** `TenantDatabaseScheduler(DatabaseScheduler)` overrides `apply_entry()`:
  - **No `PeriodicTaskConfig`:** falls back to standard Beat behavior (single dispatch in `public`).
  - **With `PeriodicTaskConfig`:** resolves `config.get_target_tenants()` (`Tenant.objects.provisioned()`) and fans out one independent task per eligible tenant with `_schema_name` in shallow-copied `headers` (never mutating `entry.options` or advancing schedule state per tenant).
  - Isolates per-tenant publication errors so one tenant failure does not block remaining tenants.

## Models

| Model | Schema | Role | Swappable Key |
| :--- | :--- | :--- | :--- |
| `PeriodicTaskConfig` | `public` | Composition (`OneToOneField`) around `django_celery_beat.PeriodicTask` with `run_for_all_tenants`, `run_in_public`, and `tenants` M2M. | `SCHEDULING_PERIODIC_TASK_CONFIG_MODEL` |

## Settings & Admin

| Setting | Value / Default | Description |
| :--- | :--- | :--- |
| `CELERY_BEAT_SCHEDULER` | `"core.apps.scheduling.beat.database_scheduler:TenantDatabaseScheduler"` | Active Celery Beat database scheduler. |
| `SCHEDULING_APP` | `"core.apps.scheduling"` | Installed in `DJANGO_TENANT_PUBLIC_APPS` (`public` schema only). |
| `SCHEDULING_PERIODIC_TASK_CONFIG_MODEL` | `"scheduling.PeriodicTaskConfig"` | Swappable `PeriodicTaskConfig` model key. |

- **Public-only Admin:** `PeriodicTaskConfig`, `PeriodicTask` (with `PeriodicTaskConfigInline`), `PeriodicTasks`, `CrontabSchedule`, `IntervalSchedule`, `ClockedSchedule`, `SolarSchedule`, `TaskResult`, and `GroupResult` are registered exclusively on `public_admin_site`.

## Gotchas & Operational Constraints

- **Singleton Beat:** `DatabaseScheduler` has no distributed leader election; run a single Beat process unless explicit schedule sharding/locking is added.
- **No `DoesNotExist` surprises:** Missing `PeriodicTaskConfig` intentionally means "standard public Beat task"; `run_in_public=False` (default) excludes `public` so tenant tasks never leak into `public`; empty `tenants` with `run_for_all_tenants=False` and `run_in_public=False` dispatches nothing.
- **No DB execution logs here:** Scheduling relies on structured application logging (`core.apps.scheduling.*`), not database-backed dispatch logs.
- **Short-term publication:** `short_term=True` derives a key from task name and JSON body arguments unless the caller supplies one. It suppresses repeats for that key and schema within the cache timeout. The default `on_commit=False` publishes immediately; setting it to `True` reserves the key after commit. Worker redelivery can still execute the task again.
- **Headers and options:** `TenantAwareTask` adds the schema header. Pass Celery routing options through `options`; `TaskConfig.queue` supplies a default queue.
- **Other modes:** `long_term` and `permanent` are explicit but disabled; selecting either raises `SCH003` before dispatch.
