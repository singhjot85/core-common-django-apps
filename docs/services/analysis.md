# Analysis: Core Services Extraction & Unified OTP / OTP Lockout Services

**Issue:** [#37](https://github.com/singhjot85/core-common-django-apps/issues/37)
**Branch:** `refactor/37-core-services`
**Status:** Phase 1 — Awaiting Approval

---

## 1. Context & Goals

Domain-independent services in `core` are currently scattered across domain apps (`crm/services/ocr`, `users/services/otp`, `users/services/auth_lockout`, `integrations/*/service`, and duplicated `core/backends` vs `core/utils/backends`). This creates tight coupling to `core.apps.*`, bypasses shared transport services (`EmailOTPService` calling `send_mail()` directly; `PhoneOTPService` calling `core.utils.backends.sms`), and blocks host projects from reusing services (such as delivery OTP verification + Redis attempt tracking on non-user domain models).

**Goals:**
1. Extract standalone services into `core/services/` with zero coupling to `core.apps.*`.
2. Enforce explicit `@dataclass` Input/Output contracts and `<ServiceName>ServiceLogAdapter` templates per service.
3. Enhance `core/utils/app_settings` (`SettingsType.DEFERRED_IMPORT` returning imported class, `SettingsType.SINGLETON_IMPORT` returning cached singleton instance) so services can be declared and swapped via `app_settings`.
4. Migrate `ocr`, `email`, `sms`, `payments`, `otp`, and `otp_lockout` properly (no legacy shims; update all call sites). Leave `social` in `core.apps.users` with a `TODO` comment.
5. Refactor OTP into a singular unified `OTPService` that switches dynamically between Email and SMS services and supports namespace-scoped Redis attempt tracking.

---

## 2. Input & Output Contracts (`core/services/`)

Every service defines typed `@dataclass` contracts in `contracts.py`, an abstract `<ServiceName>ServiceLogAdapter` in `adapters.py` (with a default no-op implementation), and optional provider drivers in `backends/`:

| Service | Package | Input Dataclasses | Output Dataclasses | Log Adapter Template |
| :--- | :--- | :--- | :--- | :--- |
| **OCR** | `core/services/ocr/` | `OCRInput(pdf_bytes, doc_type=None, mask_pii=False, dpi=300, lang="eng+hin", min_chars=50)` | `OCRResult(status, document_type, confidence, data, error_code)` + `DocumentData` subclasses | `OCRServiceLogAdapter` |
| **Email** | `core/services/email/` | `EmailInput(to, subject="", plain_body="", html_body=None, from_email=None, template_key=None, context={}, tracking_id=None, mock=False, extra={})` | `EmailOutput(success, tracking_id, backend, message="", traceback="")` | `EmailServiceLogAdapter` |
| **SMS** | `core/services/sms/` | `SMSInput(to, message="", template_key=None, context={}, tracking_id=None, mock=False, extra={})` | `SMSOutput(success, tracking_id, backend, message="", traceback="")` | `SMSServiceLogAdapter` |
| **Payments** | `core/services/payments/` | `PaymentChargeInput(amount, currency="USD", source="default", mock=False, extra={})`, `PaymentRefundInput(transaction_id, amount=None, currency="USD", mock=False, extra={})` | `PaymentChargeOutput(success, transaction_id, amount, currency, gateway, details, message="", traceback="")`, `PaymentRefundOutput(...)` | `PaymentServiceLogAdapter` |
| **OTP** | `core/services/otp/` | `OTPSendInput(identifier, channel, namespace="otp", purpose="login", length=6, expiry_seconds=300, template_key=None, context={}, subject=None, message=None)`, `OTPVerifyInput(identifier, code, namespace="otp", max_attempts=5, expiry_seconds=300)` | `OTPSendOutput(success, channel, identifier, tracking_id="", message="")`, `OTPVerifyOutput(valid, message, remaining_attempts=None, locked=False)` | `OTPServiceLogAdapter` |
| **OTP Lockout** | `core/services/otp_lockout/` | `LockoutRecordInput(identifier, namespace="auth", max_attempts=5, attempt_timeout=300, lockout_timeout=86400, unlock_token_timeout=86400, target=LockoutTargetSpec(...), otp_namespace=None)`, `LockoutUnlockInput(token, namespace="auth", target=LockoutTargetSpec(...))` | `LockoutStatusOutput(is_locked, remaining_attempts, unlock_token=None, locked_record_pk=None)`, `LockoutUnlockOutput(success, message, unlocked_record_pk=None)` | `OTPLockoutServiceLogAdapter` |

### `LockoutTargetSpec` (caller-owned model specifics)
Owned in `core/services/otp_lockout/contracts.py`:
- `model_name: str | None` (e.g. `"users.User"`, resolved lazily via `django.apps.apps.get_model`)
- `lookup_fields: tuple[str, ...]` (e.g. `("username__iexact", "email__iexact", "phone_number")`)
- `lock_field: str = "is_active"`
- `lock_value: Any = False`
- `unlock_value: Any = True`
- `identifier_fields: tuple[str, ...]` (e.g. `("username", "email", "phone_number")` for clearing cache keys on unlock)

`OTPLockoutService` owns cache retention (`{schema}:{namespace}_attempts:{id}`, `{schema}:{namespace}_locked:{id}`, `{schema}:{namespace}_unlock_token:{token}`), token generation/validation, and field updates on the caller-specified model, while app-specific email dispatch (`send_account_unlock_email_task`) stays in `core/apps/users` (wired via Email service, not raw `send_mail`).

---

## 3. Reuse vs New

- **Reuse & Enhance `core/utils/app_settings`:**
  - Keep `SettingsType.IMPORT` backward compatible (resolves via `import_string` at `__get__`).
  - Replace `SettingsType.DEFFERED_IMPORT` with `SettingsType.DEFERRED_IMPORT` (`"deferred_import"`) — breaking rename, publish in PR notes: defers importing until `__get__` (safe during `AppRegistryNotReady` startup) and returns the **imported class**.
  - Add `SettingsType.SINGLETON_IMPORT`: lazily imports target class at `__get__`, instantiates `cls()` once, and caches the singleton instance keyed by `(raw_value, target)` so `override_settings` in tests never leaks stale instances.
  - Stateless service design: services resolved via `SINGLETON_IMPORT` hold no mutable tenant/request state on `self`; per-call inputs, backends, and adapters are passed cleanly via contracts or constructor/call arguments.
- **Consolidate Backends (no duplication):**
  - Move `core/backends/{email,sms,payment}` and eliminate duplicates in `core/utils/backends/{email,sms}` into `core/services/{email,sms,payments}/backends/`.
  - Update `core/config/settings/base.py` (`EMAIL_BACKEND`), `core/apps/users/app_settings.py`, and `core/apps/integrations/*/app_settings.py` to point directly to `core.services.*` (no shims).
- **Unified `OTPService`:**
  - Replaces `BaseOTPService`, `EmailOTPService`, `PhoneOTPService`, and `OTPServiceFactory`.
  - Switches delivery dynamically by `channel` (`"email"` -> Email service, `"sms"` / `"phone"` -> SMS service).
  - Keeps user-existence checks (`purpose="login"`) in `core/apps/users` (caller/wrapper) so `OTPService` stays domain-agnostic for non-user models (Issue #37).
- **Social Auth (`core/apps/users/services/social/`):**
  - Left in `core/apps/users/services/social/` with a `# TODO:` note to extract IDP token verification into `core/services/` later.

---

## 4. Database, Caching, Async & Cron

- **Database:** **N/A** — Zero model changes or migrations. `EmailLog`, `SMSLog`, `PaymentLog`, `OTPLog`, `EmailTemplate`, `SMSTemplate`, `Integration`, and `CustomerIdentification` stay in `core/apps/*` and receive writes through concrete `*ServiceLogAdapter` implementations.
- **Caching:**
  - `OTPService`: `{schema}:{namespace}:code:{clean_id}` and `{schema}:{namespace}:attempts:{clean_id}` in `django.core.cache`.
  - `OTPLockoutService`: `{schema}:{namespace}_attempts:{clean_id}`, `{schema}:{namespace}_locked:{clean_id}`, and `{schema}:{namespace}_unlock_token:{token}` in `django.core.cache`.
- **Async / Cron:**
  - Service execution itself is synchronous (meant to be called inside Celery tasks for OTP/OCR/emails, or directly in sync contexts).
  - Log persistence inside app-side concrete `*ServiceLogAdapter` implementations continues to queue Celery tasks via `queue_task(..., on_commit=False)`.
  - Fix `send_account_unlock_email_task` in `core/apps/users/tasks.py` to use the Email service instead of `django.core.mail.send_mail`.
  - Fix pre-existing filter bug in `get_payment_service()` (`integration_key=IntegrationKeyChoices.PAYMENT.value` instead of `label=...`).

---

## 5. Failure Policy, Retries & Logging

- **Failure Policy:**
  - Invalid config/channel/provider or missing required target fields: fail fast (`ValueError`, `ImproperlyConfigured`, `InvalidDocumentError`) — no silent fallback ladders (AGENTS.md rule 7).
  - Transport failures (`EmailService`, `SMSService`, `PaymentService`, `OTPService`): catch execution failure, populate error message/traceback in Output dataclass, invoke `log_adapter` so failure is audited, and return `Output(success=False, ...)`.
- **Retries:** Owned by Celery task callers (`send_otp_task`, `create_otp_log_task`, `send_account_unlock_email_task`, `process_customer_identification_ocr`), not blocking HTTP threads.
- **Logging:** Services log structural events (IDs, channel, namespace, status, schema) using `logging.getLogger(__name__)`; never log raw OTP codes, passwords, or PII.

---

## 6. Tenancy, Data, Settings & Libraries vs Utils

- **Tenancy:** Cache keys in `OTPService` and `OTPLockoutService` are prefixed with `connection.schema_name`. Concrete adapters run within the active tenant schema and propagate schema context via `queue_task()`.
- **Data (Fixtures / Seeds):** **N/A** — No fixture or seed JSON changes.
- **Settings (`app_settings.py`):**
  - `UsersSettings`: add `OTP_SERVICE` (`SINGLETON_IMPORT` -> `core.services.otp.OTPService`), `OTP_LOCKOUT_SERVICE` (`SINGLETON_IMPORT` -> `core.services.otp_lockout.OTPLockoutService`), update `SMS_BACKEND` default to `core.services.sms.backends.ConsoleSMSBackend`.
  - `CRMSettings`: add `OCR_SERVICE` (`SINGLETON_IMPORT` -> `core.services.ocr.OCRService`).
  - `IntegrationsEmailSettings`, `IntegrationsSMSSettings`, `IntegrationsPaymentsSettings`: declare `EMAIL_SERVICE` / `SMS_SERVICE` / `PAYMENT_SERVICE` (`DEFERRED_IMPORT` or `SINGLETON_IMPORT`) and update default `BACKEND` paths to `core.services.*.backends.*`.
- **Placement (`core/services/` vs `core/libraries/` vs `core/utils/`):**
  - `core/services/` houses standalone operational capabilities with external I/O, transport, or domain-agnostic workflows, adhering to the same zero-`core.apps.*` rule as `core/libraries/`.
  - `pyproject.toml`: add `"core/services"` to `testpaths`.

---

## 7. Backup & Docs Impact

- **Backup Need:** **N/A** — No database schema migrations or data mutations.
- **Docs Impact:**
  - New: `core/services/Readme.md` (what services are, rules, how to add a service, service catalog + adapters/contracts).
  - Updated: `core/utils/app_settings/Readme.md` (document `DEFERRED_IMPORT` & `SINGLETON_IMPORT`), `core/apps/crm/Readme.md`, `core/apps/integrations/Readme.md`, `core/apps/users/Readme.md`, `core/utils/Readme.md`, `docs/Readme.md`.

---

## 8. Phased Migration Plan (One Phase = One Commit)

1. **Phase 1 — Branch & Analysis:** `docs/services/analysis.md` on `refactor/37-core-services` *(current phase)*.
2. **Phase 2 — `app_settings` Types + `core/services/` Foundation:** Update `core/utils/app_settings/types.py` (`DEFERRED_IMPORT`, `SINGLETON_IMPORT`, unit tests), scaffold `core/services/` (`__init__.py`, `base.py`, `Readme.md`), and add `"core/services"` to `pyproject.toml` `testpaths`.
3. **Phase 3 — Extract OCR Service (`core/services/ocr/`):** Move from `core/apps/crm/services/ocr/`, add `OCRInput` + `OCRServiceLogAdapter` + `OCRService`, delete old `crm/services/ocr/`, update `crm` callers (`app_settings`, `tasks.py`, `serializers.py`), add unit & CRM tests.
4. **Phase 4 — Extract Email, SMS & Payments Services (`core/services/{email,sms,payments}/`):** Move services + consolidate `core/backends/` & `core/utils/backends/`, add dataclasses & `*ServiceLogAdapter` templates, wire `integrations` adapters/facades + `CRM`/`Users` settings references, remove old service/backend dirs, add unit & integration tests (including Payments).
5. **Phase 5 — Singular `OTPService` & `OTPLockoutService` (#37):** Implement unified `core/services/otp/` (switching Email/SMS services, namespace-isolated Redis attempt tracking) and `core/services/otp_lockout/` (cache retention owned by service, model specifics passed by caller); wire `core/apps/users` adapters, serializers, tasks (including `send_account_unlock_email_task` via Email service), add `# TODO` on `social`, delete `users/services/otp` & `users/services/auth_lockout.py`, update unit & app workflow tests.
6. **Phase 6 — Docs, Graphify & Verification:** Update all module `Readme.md`s and `docs/Readme.md`, run `make t`, `poetry run pre-commit run --all-files`, `graphify update .`, and open PR closing `#37`.
