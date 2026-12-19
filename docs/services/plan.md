# Service, integration, and communication refactor plan

Status: design plan. No implementation or migration has been performed.

## Goal and ownership

Separate application capabilities from third-party providers, and give service logs a consistent dispatch path without putting every log table in one app.

| Area | Owns | Does not own |
| --- | --- | --- |
| `core/services/` | Reusable workflows, typed input/output contracts, delivery orchestration, and provider interfaces | Django log models, templates, provider credentials |
| `core/apps/integrations/` | Provider configurations, credentials, and provider-specific client implementations such as Twilio | Email, SMS, or OTP as product capabilities |
| `core/apps/communications/` | Email/SMS templates, delivery log models, rendering, and application-facing send helpers | Provider credentials or OTP verification state |
| `core/apps/communications/in_app/` | Optional inbox, message, recipient, and read-state models and workflows | A required dependency of the parent communications app |
| Domain apps, such as `users` | Domain-specific logs and rules, including OTP authentication events | Generic transport behavior |

Keep the provider interface beside its service. A provider-specific implementation lives with that provider's integration and implements the interface. A provider may support multiple channels. The service receives or resolves the configured implementation without importing a concrete provider client.

The communications app owns template storage and lookup and supplies a renderer. Email/SMS services orchestrate template retrieval, invoke rendering, perform delivery, and return typed outcomes. In-app messaging is a separate Django app with its own label and host-owned migrations, installed only by hosts that need it. The parent app must not depend on the optional app.

## Service log protocol

1. Each persistent log model declares a stable, namespaced `REGISTRY_KEY`, for example `users.otp`. Its app registers that key with a resolver for the configured swappable model, not a concrete model captured at import time.
2. A caller passes `log_registry_key` to a service operation. The caller owns this choice because the same reusable service may serve different domains. No key means no database log unless the operation explicitly requires one. An unknown explicit key is a configuration error.
3. The service emits an event describing the operation and outcome. Its logging path queues one generic service-log task through `queue_task()` with an idempotency key and the active schema context. No model class or service instance is passed to Celery.
4. The task resolves the registry key in the worker, gets the configured log model, and calls its `record_service_event(...)` class method. The model owns the translation from event data to its fields. A shared `ServiceLogModelMixin` defines this contract; concrete models implement it.
5. Python application logging is an explicit registry target if desired. A missing registration must not silently fall back to it.

The queued event needs a stable service key, event type, correlation ID, and JSON-serializable fields. Define a versioned event contract before replacing adapters. Whitelist log fields for each event: never queue OTP codes, provider secrets, or unmasked PII merely because they appear in a service input/output object. The worker must use the tenant schema carried by `queue_task()`. Decide whether log failures should retry or alert without retrying the delivery itself.

This replaces per-service log-creation tasks and persistence-only log adapters. Keep other adapters or callbacks that perform real domain work; for example, `UsersOTPLockoutLogAdapter` also initiates an account-unlock email and is not simply a log writer. Existing email/SMS/OTP service calls and application facades should retain their public behavior during the transition.

## Model placement

Move `EmailTemplate`, `SMSTemplate`, `EmailLog`, and `SMSLog` to communications. Keep `OTPLog` in users because it describes authentication. Keep domain-specific OCR audit data in CRM if database persistence is added. Payment records should be owned by the payment capability when it is enabled; provider credentials remain in integrations. Do not create a Django model automatically when a service subclasses `BaseService`.

Email/SMS delivery records and OTP authentication records may both exist for one OTP send. They represent different events and should be linked by a correlation ID if cross-channel tracing is needed.

## Migration sequence

1. Define the app boundaries, event contract, registry API, and naming rules. Check all current uses of service adapters, template getters, swappable settings, and host migration modules.
2. Add the communications app and migrate email/SMS templates, logs, settings, factories, tasks, admins, and facades. Plan app-label, table, foreign-key, swappable-key, and host migration changes together; preserve existing data. Keep the optional in-app app out of the required app list.
3. Move provider-specific clients to integrations and wire service interfaces to them. Preserve mock/console behavior and per-tenant provider selection.
4. Add the generic service-log task, registry, and model mixin. Register model resolvers during app initialization and migrate one service at a time, beginning with OTP or email. Remove obsolete persistence-only adapters/tasks after callers have moved.
5. Verify tenant isolation, host model overrides, queue idempotency, missing-key failures, event serialization and redaction, provider errors, and unchanged public send behavior. Update module Readmes in the same changes as behavior and layout.

Before applying host migrations or data changes, run `make db-dump` and record the dump filename. Stop and report stale migrations or test database errors rather than repairing database state automatically.

## Separate follow-up: append-only OTP audit

`UsersOTPServiceLogAdapter` currently changes the latest sent `OTPLog` to verified. Audit records should instead be append-only. In a separate OTP-flow task, define send, delivery-failure, verification-success, and verification-failure events; add a stable correlation ID and decide how the verification event references its send event. Replace the update-to-latest lookup with inserts. This is not a prerequisite for documenting or starting the service architecture refactor, but the new log protocol should support distinct event types so the later change does not require another redesign.
