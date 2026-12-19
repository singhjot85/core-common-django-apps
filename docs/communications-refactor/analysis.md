# Service logs and communications refactor

Status: Phase 1 analysis for [the service plan](../services/plan.md). No implementation or migration has run.

## Contract and ownership

- `core/services/` keeps the typed email, SMS, and OTP inputs and outputs, delivery workflows, and provider interfaces. `core/apps/communications/` owns email and SMS templates, rendering, delivery logs, and send helpers. `core/apps/integrations/` owns provider credentials and the concrete SendGrid and Twilio clients. `users` retains `OTPLog`. The optional in-app messaging app is a separate phase and is not a dependency of communications.
- Keep the existing `send_email()` and `send_sms()` boolean results, `send_email_result()` and `send_sms_result()` typed outputs, and service getters. Keep console/mock behavior and tenant-specific `Integration` selection.
- A caller chooses a namespaced `log_registry_key`, such as `users.otp`. Omission means no database log unless the operation requires one. Reject an unknown explicit key. Register a resolver for the configured swappable model, not a model class captured at import.
- Define a versioned JSON event with `service_key`, `event_type`, `correlation_id`, and fields allowed for that event. The generic log task resolves the key in the worker and calls the model's `record_service_event(...)` class method. A shared abstract `ServiceLogModelMixin` defines that method. Python application logging is available only through an explicit registration.

## Existing code and reuse

- `BaseService` already resolves tenant `Integration` records and routes to live or mock services. Email/SMS contracts and their console backends already exist. Keep these interfaces while moving the SendGrid and Twilio implementations from `core/services/{email,sms}/backends/` into integrations.
- The email and SMS facades in `core/apps/integrations/{email,sms}/utils.py` render templates and pass `IntegrationEmailServiceLogAdapter` or `IntegrationSMSServiceLogAdapter` to the services. Those adapters queue `log_email_dispatch` and `log_sms_dispatch`. `UsersOTPServiceLogAdapter` queues `create_otp_log_task` and updates the latest sent `OTPLog` on verification. Move each caller before removing its persistence-only adapter or task.
- Keep `UsersOTPLockoutLogAdapter`: it also queues an account-unlock email. Keep the current OTP verification behavior in this refactor; append-only OTP audit is the separate follow-up in the plan.
- Place reusable registry code and the model mixin in `core/libraries/`; place event creation and dispatch with the services. No new cron, fixture, or development seed data is needed.

## Database and migration

- The four email/SMS models are currently tenant models under labels `integrations_email` and `integrations_sms`. Their swappable keys are `INTEGRATIONS_EMAIL_*` and `INTEGRATIONS_SMS_*`; each log has a foreign key to its channel template. The sample host maps both labels to `sample_project/db_migrations/` in local and test settings.
- Move models to `core.apps.communications.email` and `.sms` with new app labels and swappable keys. Plan old and new migration state, table names, foreign keys, content types, and permissions together. Keep old tables available until copied rows and relationships have been checked in every tenant schema. Do not apply migrations or remove old tables before a `make db-dump`; record the dump filename.
- Each delivery creates one channel log event; an OTP send may also create a separate authentication log. Use a stable correlation ID to relate them. Check actual tenant row counts before choosing copy batch size. No generic service-log table is planned.
- Move channel settings to communications `app_settings.py`; keep credentials in integrations. Existing hosts do not override the four channel models or use the old channel settings, so no compatibility layer is needed for those keys. Update app lists and host `MIGRATION_MODULES` when labels change. Moved admins must use `CoreAdminBase`.

## Async, failures, and privacy

- Send the log event through `queue_task()` after commit with the active schema and an idempotency key. The worker uses `TenantAwareTask` schema context. A failed log write must not resend the email, SMS, or OTP. Retry only transient log-write failures with bounded attempts; report exhaustion by event ID and schema. Invalid keys, versions, and non-JSON fields fail before queueing.
- Use an explicit field list for each event. Never copy complete input/output contracts into Celery arguments. Current log tasks pass raw recipients, subject, template context, message, and traceback and log recipients. Keep OTP codes, tokens, credentials, bodies, and raw provider errors out of the new event. If a recipient must be stored in a log row, define its masking and retention separately and use `ContentMaskingUtils` when logging it.
- The required `queue_task()` refactor is present. `TaskConfig` hashes the schema, task name, and caller key; `cache.add()` atomically reserves that key across publishers before `apply_async()`. A failed publication releases its reservation. The generic log task can use this distributed guard. Worker redelivery can still run a task again, so log insertion also needs a durable duplicate guard.

## Verification and docs

- Test event validation, unknown keys, JSON serialization, sensitive-field exclusion, duplicate delivery, worker retries, swapped model resolution, and tenant isolation. Verify unchanged send results, provider errors, and console/mock routing. Run narrow tests and then `make t`; stop and report stale migrations or reused test database errors.
- Update `core/services/Readme.md`, `core/apps/integrations/Readme.md`, `core/apps/users/Readme.md`, the moved channel Readmes, and new communications Readmes in the same changes as their code. The existing channel Readmes are TODO stubs.

## Review phases

1. Confirm the event contract, registry API, app labels, and migration mapping.
2. Add communications and migrate the four models and channel facades with data-preserving host migrations.
3. Move provider clients and retain mock and per-tenant routing.
4. Add the generic log task and convert one log producer at a time.
5. Verify tenant and host behavior; update the affected Readmes.

## Open points

- Set the permitted persisted recipient fields, masking policy, retry count, and failure alert destination before implementing the generic task.
