# Analysis: service logs, communications, and provider ownership

Status: Phase 1 design for `docs/services/plan.md`. No implementation or migration has run.

## Scope and contracts

Email and SMS callers retain the current `send_email()` / `send_sms()` boolean result and `send_*_result()` typed output. `core/services/` keeps typed service contracts and provider interfaces. `core/apps/communications/` owns channel templates, delivery logs, rendering, and send facades. `core/apps/integrations/` owns credentials and concrete Twilio and SendGrid clients. `users` retains OTP authentication logs and rules. Optional in-app messaging is a separate follow-up.

Define a versioned JSON `ServiceEvent` carrying the service identifier, event type, correlation identifier, and an event-specific allowlist of fields. A caller supplies a log registry identifier; omission means no DB log unless that operation requires one. An unknown explicit identifier is a configuration error. The generic task resolves a registered callable in the worker and invokes the configured model's `record_service_event(...)` class method. Register resolvers, not model classes captured at import. A `ServiceLogModelMixin` defines the contract. Python logging requires an explicit registry target.

## Reuse and phased implementation

Reuse existing typed email/SMS/OTP service contracts, swappable getters, and `queue_task()`. Put the reusable registry and model mixin in `core/libraries/`; put event construction and dispatch in `core/services/`. `queue_task()` currently lacks idempotency, so add a schema-scoped key and tests before replacing adapters.

1. Add the versioned event, registry, generic task, validation, redaction, and idempotent queue dispatch.
2. Scaffold communications with the `create-django-app` workflow. Move channel models, settings, factories, admins, rendering, facades, and tests.
3. Move Twilio and SendGrid implementations into integrations provider modules. Preserve setting-based backend selection and console/mock routing.
4. Register log model resolvers and migrate one service at a time. Remove persistence-only adapters and channel log tasks after callers move.
5. Verify host overrides, tenant isolation, queue behavior, provider errors, and unchanged public sends.

Keep the OTP verification adapter's current mutation of the latest `OTPLog` in this refactor; append-only OTP audit is a separate task. Keep `UsersOTPLockoutLogAdapter`, which also triggers the unlock email.

## Database and data

Email and SMS currently have tenant-only labels `integrations_email` and `integrations_sms`, four swappable models, and host migrations under `sample_project/db_migrations/integrations_{email,sms}/`. Each log has an FK to its template using the old swappable setting. App defaults and installed lists live in `core/config/settings/base_models.py`; migration mappings live in `sample_project/config/settings/{local,test}.py`; app resolver bundles and dependencies name the old apps.

Recommended target: `core.apps.communications.email` and `.sms` under a common capability, with labels `communications_email` and `communications_sms` and new swappable keys. Keep old apps installed during a transition migration. Create new tables, copy rows with primary keys and template relationships in every tenant schema, switch reads/writes, then retire old apps in a later phase. Host projects own concrete migrations. Host-swapped models require an explicit old-to-new mapping. Compare row counts and FK relationships per tenant before old table removal. This is a data migration, so run `make db-dump` first and record its filename. Stop on stale migrations or reused test DB errors.

Changing labels also changes Django content types and admin permissions; migrate references deliberately. Moved admins must subclass `CoreAdminBase`; existing email/SMS admins currently use `admin.ModelAdmin`. No new fixtures or seed JSON are needed. Existing template rows are production data to copy. Query volume should be one insert per event plus FK checks; measure actual table sizes before planning copy batches.

## Async, cache, tenancy, failures, and logging

The generic log path uses `queue_task()` with an idempotency key and active schema. Dispatch must occur on commit, never after rollback. The worker uses the schema propagated by `TenantAwareTask`; it never infers schema from event fields. A log task may retry with bounded backoff and alert on exhaustion, but must never replay delivery. No cron is needed. Existing OTP and template cache behavior stays; review any cache key that contains model identity after the move.

Reject unknown registry keys, malformed event versions/types, missing required fields, and non-JSON values before queueing. Allowlist fields per event: never queue OTP codes, provider secrets, raw recipients, rendered bodies, template contexts, or tracebacks by default. Current channel log tasks queue raw recipient, subject, context, and traceback and log recipient, so their replacement needs explicit masking via `ContentMaskingUtils` if a recipient must persist. Application logs carry correlation ID, service/event key, status, and schema only. Provider failures continue to produce typed unsuccessful outputs and one log event; no synchronous request retry.

`Integration.integration_key` has no unique constraint. `BaseService` currently treats `MultipleObjectsReturned` as a missing integration and can route to mock. Preserve current global channel backend selection during this relocation. Per-tenant provider routing needs a later active/unique selection rule.

## Settings and docs

Move channel defaults from `CORE_INTEGRATIONS_EMAIL_SETTINGS` and `CORE_INTEGRATIONS_SMS_SETTINGS` to communications settings; provider credentials stay in integrations. Decide compatibility for hosts using old settings. Update `core/services/Readme.md`, `core/apps/integrations/Readme.md`, channel Readmes, `core/apps/users/Readme.md`, and new communications Readmes in the same phases as code. Current channel Readmes contain TODO stubs. Update tests in `core/tests/integrations_{email,sms}/`, service tests, and `core/tests/test_celery_tasks.py`.

## Open decisions for review

- Confirm child app labels and duration of old import/settings compatibility. Recommendation: one transition release for imports; explicit settings migration.
- Confirm handling and row volume of host-swapped models. Recommendation: per-host mapping and row-count checks before copy.
- Choose log retry attempts and alert sink. Recommendation: bounded retries with an error metric, without delivery replay.
- Confirm masked metadata permitted in delivery logs. Recommendation: status, backend, template ID, and correlation ID by default.
