# Scheduling (`core.apps.scheduling`)

Shared infrastructure for registering and coordinating periodic and asynchronous work in a multi-tenant deployment using Celery, Celery Beat, PostgreSQL, and `django-tenants`.

## Purpose & Boundary

- Owns *when* a periodic entry is triggered, *which* provisioned tenant schemas receive work, and explicit `_schema_name` propagation across the Celery broker boundary (`core.apps.scheduling.celery`).
- Does **not** own domain business rules, policy evaluation, task FSMs/retries, or execution lifecycles of consuming libraries (such as Sentinel).
- Celery Beat is a scheduler, not an executor: Beat evaluates due schedules in PostgreSQL, publishes messages to the broker, and does not wait for completion or guarantee exactly-once delivery (consumers must be idempotent).

## Architecture

- **Celery App (`core.apps.scheduling.celery`):** `TenantAwareCeleryApp` and `TenantAwareTask` automatically inject `_schema_name` headers on publish and switch/restore database schema context via `task_prerun` / `task_postrun` signals (`tenant_aware.py`).
- **Task queueing (`core.apps.scheduling.utils`):** `TaskConfig` controls commit timing, result storage, routing, and a cache guard for repeated publications. Task body arguments stay separate from Celery `options`.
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
| `CORE_SCHEDULING_SETTINGS.TASK_IDEMPOTENCY_TIMEOUT` | `3600` seconds | `Settings` descriptor in `app_settings.py`; default cache reservation lifetime for `TaskConfig`. |

- **Public-only Admin:** `PeriodicTaskConfig`, `PeriodicTask` (with `PeriodicTaskConfigInline`), `PeriodicTasks`, `CrontabSchedule`, `IntervalSchedule`, `ClockedSchedule`, `SolarSchedule`, `TaskResult`, and `GroupResult` are registered exclusively on `public_admin_site`.

## Task Queue API

| Entry point | Role |
| :--- | :--- |
| `import_task(path)` | Resolve a dotted path to a Celery `DjangoTask`; invalid paths or objects raise `SCH001`. |
| `TaskConfig` | Set publication behavior. `get_default_config()` builds a config; `queue_task()` validates it and publishes or registers an `on_commit` callback. |
| `queue_task(task, *args, task_config=None, options=None, **kwargs)` | Use a supplied config or build one, keeping Celery options separate from task body arguments. Immediate calls return a Celery result or `None` for a duplicate; deferred calls return `None`. |

`core.utils.tasks.queue_task` remains a separate legacy API with its own defaults and argument shape. It does not dispatch through `TaskConfig`.

## Gotchas & Operational Constraints

- **Singleton Beat:** `DatabaseScheduler` has no distributed leader election; run a single Beat process unless explicit schedule sharding/locking is added.
- **No `DoesNotExist` surprises:** Missing `PeriodicTaskConfig` intentionally means "standard public Beat task"; `run_in_public=False` (default) excludes `public` so tenant tasks never leak into `public`; empty `tenants` with `run_for_all_tenants=False` and `run_in_public=False` dispatches nothing.
- **No DB execution logs here:** Scheduling relies on structured application logging (`core.apps.scheduling.*`), not database-backed dispatch logs.
- **Short-term publication:** `TaskConfig.short_term=True` derives a key from the schema name, task name, and JSON body arguments unless the caller supplies `idempotency_key`. It suppresses repeat publications during the cache timeout. `TaskConfig.on_commit=False` publishes immediately; `True` reserves the key only after commit. A failed publish releases its own reservation. Worker redelivery can still execute the task again.
- **Config and options:** `TaskConfig.get_default_config()` does not validate until `queue_task()` runs. Unknown config fields are ignored. When a `task_config` is supplied, the module wrapper's `on_commit`, `ignore_results`, and `idempotency_key` arguments are not applied. `TaskConfig.queue` replaces `options["queue"]`, including when its value is `None`; `ignore_results` replaces `options["ignore_result"]`.
- **Headers:** `TenantAwareTask` adds the schema header when the task is published.
- **Other modes:** `long_term` and `permanent` are explicit but disabled; selecting either raises `SCH003` before dispatch.
