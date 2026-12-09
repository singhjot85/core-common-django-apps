# Scheduling (`core.apps.scheduling`)

Public-schema Celery app, multi-tenant Beat scheduler, and Celery/Beat/Results Django Admin registration.

## Purpose

- Hosts the `TenantAwareCeleryApp` / `TenantAwareTask` wiring (`core.apps.scheduling.celery`) so Celery workers propagate and restore `_schema_name` across task boundaries.
- Extends `django-celery-beat`'s `DatabaseScheduler` (`TenantDatabaseScheduler`) to fan out periodic tasks to eligible provisioned tenants without duplicating `PeriodicTask` definitions.
- Registers `PeriodicTaskConfig`, `django-celery-beat`, and `django-celery-results` admins exclusively on `public_admin_site`.

## Models

| Model | Schema | Role | Swappable Key |
| :--- | :--- | :--- | :--- |
| `PeriodicTaskConfig` | `public` | Attaches `run_for_all_tenants` or explicit `tenants` M2M to a `PeriodicTask`. | `SCHEDULING_PERIODIC_TASK_CONFIG_MODEL` |

## Settings

| Setting | Default | Description |
| :--- | :--- | :--- |
| `CELERY_BEAT_SCHEDULER` | `"core.apps.scheduling.beat.database_scheduler:TenantDatabaseScheduler"` | Active Celery Beat scheduler class. |
| `SCHEDULING_APP` | `"core.apps.scheduling"` | Installed in `DJANGO_TENANT_PUBLIC_APPS`. |
| `SCHEDULING_PERIODIC_TASK_CONFIG_MODEL` | `"scheduling.PeriodicTaskConfig"` | Swappable `PeriodicTaskConfig` model key. |

## Gotchas

- `PeriodicTask` rows without a `PeriodicTaskConfig` execute once in the `public` schema (standard Beat behavior).
- `get_target_tenants()` filters via `Tenant.objects.provisioned()` (`is_active=True`, `is_removed=False`, `status="ready"`).
- Fan-out dispatches copy `entry.options` and inject `_schema_name` in `headers` without mutating the shared `ScheduleEntry`.
