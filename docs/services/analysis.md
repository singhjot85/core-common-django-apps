# Analysis: Core Services, Integrations, and Domain Boundary Refactor

**Branch:** `codex/services-communications-refactor`
**Status:** In progress — all core services (email, SMS, `send_otp`, `verify_otp`, `lockout_otp`, `auth_lockout`, OCR, payments), fixtures/seeders, `users` call-site migration, and legacy cleanup are complete; only tests remain.

This document tracks the actual implemented architecture and remaining lifecycle phases. Where it differs from [`plan.md`](./plan.md), the implementation takes precedence.

---

## 1. Boundaries & Ownership

| Area | Owns | Does not own |
| :--- | :--- | :--- |
| `core/services/` | Reusable workflows (`BaseService`), mini-serializer dataclass contracts (`BaseServiceContract`), generic log queuing (`queue_service_log()`), `service_log_registry`, lifecycle signals | Django log models, templates, provider credentials, domain business rules, model field mutations |
| `core/apps/communications/` | Email/SMS templates, template fixtures/seeders (upcoming phase), delivery logs, rendering, `CommunicationsSettings`, and send helpers | Provider credentials, OTP verification state |
| `core/apps/integrations/` | Provider records (`Integration`), credentials, payment/provider utilities | Email, SMS, or OTP orchestration |
| Domain apps (e.g. `core/apps/users/`) | Append-only `OTPLog` model (`users.otplog`), `record_service_log()` translation, user existence checks, `on_lock`/`on_unlock` DB callbacks, caller-supplied `delivery_callable` + `template_key` | Generic OTP cache/hash/lockout mechanics, manual lockout triggering |

Key rules from the current implementation:
- **No `SINGLETON_IMPORT` for services.** Callers obtain services through `get_<service>_service()` factories because provider selection, credentials, and mock routing vary per call and tenant.
- **No `*ServiceLogAdapter` classes.** Services call `queue_service_log(service, log_key, input_data, output, idempotency_key=...)`, which dispatches one Celery task (`record_service_log_task`). Registered log models implement `ServiceLogModelMixin.record_service_log(input_data, output, **log_fields)`.
- **No credentials cached on service instances.** `BaseService.__new__` resolves a string `integration` key to an active tenant `Integration` and chooses `MOCK_SERVICE_CLASS` when `integration.mock` is True. Credentials are not stored on `self`.
- **Fail-fast log keys.** `log_key=None` logs a warning and skips persistence. An unregistered non-null `log_key` raises `ImproperlyConfigured`.
- **No model mutations inside OTP services.** `LockoutOTPService` never calls `django_apps.get_model()` or `record.save()`. Callers own model updates through `on_lock` / `on_unlock` callbacks or `pre_otp_*` / `post_otp_*` signals.

---

## 2. Service Contracts, Normalization & Append-Only Log Protocol

Every input/output contract passed to `queue_service_log()` subclasses `BaseServiceContract` (`core/services/base.py`) and acts as a **mini-serializer**:
- `__post_init__` calls `clean()`.
- `__setattr__` invokes `_clean_<field>(value)` when defined (fixed from 3-arg `hasattr` to `getattr`).
- `to_dict()` recursively normalizes `Enum`, `date`/`datetime`, dicts, and sequences, with optional `_normalize_<field>(value)` overrides.

OTP contracts (`core/services/otp/contracts.py`) own all normalization via `normalize_identifier()` and per-field `_clean_*` hooks (`_clean_channel`, `_clean_identifier`, `_clean_code`, `_clean_token`, `_clean_namespace`). `_clean_channel` accepts only exact `OTPChannelTypes` values (`"phone"` or `"email"` — no `"sms"` alias).

### Server-side `reference_id` correlation (append-only `OTPLog`)
- `AbstractOTPLog` inherits `reference_id` from `BaseLogModel` (no migration required).
- `AbstractOTPLog.record_service_log()` is now strictly **append-only** (always inserts a new row; no lookup/update of prior `SENT` rows).
- **Server-side cache carries `reference_id` across the lifecycle** (never trusted to the client):
  1. `SendOTPService.send()` creates `reference_id = input_data.reference_id or str(uuid.uuid4())` and caches it via `BaseOTPService.set_otp_cache(..., reference_id=reference_id)` under `{schema}:{namespace}_ref:{identifier}`.
  2. `clear_otp_cache()` preserves the `ref` key by default (`clear_ref=False`) so lockout/unlock events can still link to the originating send event.
  3. `LockoutOTPService` resolves `reference_id` from cache, stores `{"identifier", "reference_id"}` inside the `unlock_token` cache entry, and passes that same `reference_id` to `verify_and_unlock` and `queue_service_log()`.

### Unified cache key helper
All OTP/lockout cache keys use one helper on `BaseOTPService`:
`BaseOTPService.cache_key(identifier, *, namespace="otp", suffix="")` → `{schema}:{namespace}[_{suffix}]:{identifier}`.

### Redaction rule
Services strip sensitive fields before calling `queue_service_log()`:
- `SendOTPService` clears `output.code`.
- `LockoutOTPService` clears `input_data.identifier`, `input_data.token`, `output.unlock_token`, and `output.identifier`.

---

## 3. Current Service Status

| Service | Location | Status | Notes |
| :--- | :--- | :--- | :--- |
| **Email** | `core/services/email/` | Refactored | `BaseEmailService`, `EmailService`, `MockEmailService`; caller supplies `backend_class`, `log_key`, `default_from_email` |
| **SMS** | `core/services/sms/` | Refactored | `BaseSMSService`, `SMSService`, `MockSMSService`; caller supplies `backend_class`, `log_key`, `default_from_number` |
| **OTP (base + signals)** | `core/services/otp/service/base.py`, `signals.py` | Refactored | Single `cache_key()` helper, HMAC hashing, `set_otp_cache`/`get_reference_id`/`clear_otp_cache`, `deliver()` hook with lifecycle signals |
| **OTP Send** | `core/services/otp/service/send_otp.py` | Refactored | Generates/caches code + `reference_id`, emits `pre_otp_send`/`post_otp_send`, optionally calls injected `delivery_callable` via `deliver()`, queues redacted append-only log |
| **OTP Lockout** | `core/services/otp/service/lockout_otp.py` | Refactored | Zero model mutations; uses `on_lock`/`on_unlock` callbacks + signals, links `reference_id` from cache, delegates unlock notification to `BaseOTPService.deliver()`, queues redacted append-only log. Legacy `core/services/otp_lockout/` kept until callers migrate |
| **OTP Verify** | `core/services/otp/service/verify_otp.py` | Refactored | Verifies HMAC digest, clears OTP + `ref` on match, auto-delegates failures to `LockoutOTPService.record_failed_attempt()` (including `on_lock` and `deliver`), emits `pre_otp_verify`/`post_otp_verify`, queues redacted append-only log |
| **OCR** | `core/services/ocr/` | Refactored | `BaseServiceContract` inputs/outputs, redacted logs, DB-backed `ocr_configuration` from CRM |
| **Payments** | `core/services/payments/service/` | Refactored | Split into `BasePaymentService`, `PaymentChargeService`, and `PaymentRefundService` (with mock subclasses); zero `core.apps.*` imports, `BaseServiceContract` with JSON-safe `Decimal` serialization, caller-supplied `backend_class`, redacted `source` in logs |

---

## 4. Planned Lifecycle Phases (Remaining Work)

1. **Phase A — `verify_otp.py` (`VerifyOTPService`)** *(done)*:
   - Subclasses `BaseOTPService`, reads `reference_id` from cache, auto-triggers `LockoutOTPService.record_failed_attempt()` on mismatch with `on_lock` + `deliver` forwarding, emits `pre_otp_verify`/`post_otp_verify`, redacts `code` before logging, and exports `get_verify_otp_service()`.
2. **Phase B — Template fixtures & seeders in `core/apps/communications/`** *(done)*:
   - Renamed `EmailTemplateInterfaceTypeChoices.AUTH` → `OTP_SEND` (`otp_send`) and added `OTP_VERIFICATION` (`otp_verification`) and `ACCOUNT_UNLOCK` (`account_unlock`).
   - Added `OTP_SEND` (`otp_send`) and `ACCOUNT_UNLOCK` (`account_unlock`) to `SMSTemplateInterfaceTypeChoices` (alongside `otp`).
   - Added `EmailTemplateFixtureSeeder` and `SMSTemplateFixtureSeeder` (`is_fixture=True`, `GetorCreateObject`, `TENANT_TYPE_ORGANIZATION`) in `core/apps/communications/fixtures/seeder.py`, loading separate formatted `.txt`/`.html` template files via `get_template()` / `get_html_template()`.
   - Added production JSON metadata and separate `.txt`/`.html` body files under `fixtures/email_template/` and `fixtures/sms_template/`.
3. **Phase C — `core/apps/users/` call-site migration** *(done)*:
   - `BaseOTPVerificationSerializer` checks `if is_user_locked(identifier):` and calls `get_verify_otp_service().verify(...)` directly with automatic lockout, `on_lock=lock_user_account`, `deliver=True`, `delivery_callable=deliver_account_unlock_email`, and `template_key="account_unlock"`.
   - `core/apps/users/utils.py` owns `lock_user_account()` / `unlock_user_account_record()` DB callbacks, `deliver_otp()` / `deliver_account_unlock_email()` delivery hooks, and `get_lockout_otp_service()` helpers (replacing `core.services.otp_lockout` and `LockoutTargetSpec`).
   - `core/apps/users/tasks.py` calls `get_send_otp_service().send(...)` with `deliver_otp` + `otp_send` template keys, and `send_account_unlock_email_task` renders via `communications.utils.send_email(..., template_key, {"unlock_url": ...})`.
   - `core/services/__init__.py` exports `get_send_otp_service`, `get_verify_otp_service`, and `get_lockout_otp_service` (replacing the removed `get_otp_service`).
4. **Phase D — Dedicated `auth_lockout` service & session revocation** *(done)*:
   - Added `core/services/auth_lockout/` (`AuthLockoutService`, `BaseServiceContract` inputs/outputs, `pre_auth_*`/`post_auth_*` signals, `get_auth_lockout_service()`).
   - Added `revoke_user_sessions(user)` in `core/apps/users/utils.py` (deletes active Django `Session` rows and blacklists `OutstandingToken` JWT refresh tokens) and invoked it inside `lock_user_account()`, so both OTP and password lockouts revoke active sessions.
   - Switched `record_user_failed_attempt()`, `is_user_locked()`, `clear_user_attempts()`, and `unlock_user_account()` to `get_auth_lockout_service()` with `log_key=None` (removes `# TODO:` and keeps password failures out of `users.otplog`).
5. **Phase E — Cleanup & exports** *(done)*:
   - Retired `core/services/otp_lockout/`, `core/services/otp/old-service.py`, and `core/services/tests/`.
   - Removed `get_otp_lockout_service` export from `core/services/__init__.py` and updated `core/services/Readme.md` and `core/apps/users/Readme.md`.
6. **Phase F — Refactor OCR service** *(done)*:
   - Replaced broken `validate_log_key` / raw-dict `queue_service_log()` usage in `core/services/ocr/service.py` with `BaseServiceContract` + `service=self.service_label` + redacted output (`pdf_bytes` omitted via `_normalize_pdf_bytes`, `data` stripped before queuing).
   - Added `OCR_CONFIGURATION` (`ocr_configuration`) in `core/apps/crm/interface_types.py`, production fixture `core/apps/crm/fixtures/configuration/ocr_configuration.json`, and `OCR_*` `Configuration` descriptors in `core/apps/crm/app_settings.py`.
   - Updated `core/apps/crm/tasks.py` to pass all DB-backed OCR parameters (`dpi`, `lang`, `min_chars`, `mask_pii`, `max_size`, `max_pages`) into `OCRInput`, and forwarded `max_size`/`max_pages` to `validate_pdf()`.
7. **Phase G — Tests:**
   - Intentionally deferred until Phase F completes. Update unit and workflow tests for split services, `auth_lockout`, session revocation, and refactored OCR.

---

## 5. Open Points

1. **Cache key ownership:** All OTP/lockout cache keys are currently consolidated into `BaseOTPService.cache_key(identifier, *, namespace="otp", suffix="")`. Confirm whether keeping this single helper on `BaseOTPService` is sufficient or if cache-key formatting should be moved out to a host-configurable callback/setting.
2. **Status choices for lockout/unlock rows in `OTPLog`:** `OTPDeliveryStatusChoices` currently contains `pending`, `sent`, `failed`, `verified`, `expired`. When `users` begins passing `log_key="users.otplog"` to `LockoutOTPService`, consider adding `failed_attempt`, `lockout_triggered`, and `account_unlocked` choices if strict choice validation/display labels are desired.
