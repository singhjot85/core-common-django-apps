# Core Services (`core.services`)

Standalone, domain-agnostic operational services usable from any core app or host project without coupling to specific domain models.

## Purpose & Boundaries

- **What services do:** Encapsulate operational workflows (OCR extraction, Email/SMS/Payment dispatch, OTP generation/verification, OTP/auth attempt lockout) behind typed `@dataclass` Input/Output contracts and optional `<ServiceName>ServiceLogAdapter` persistence hooks.
- **Zero app coupling:** Modules inside `core/services/` never import from `core.apps.*`. App-specific database models (`OTPLog`, `EmailLog`, `SMSLog`, `PaymentLog`, `CustomerIdentification`, `User`), templates, and concrete log persistence are injected by callers or implemented in app-side adapters.
- **Central service getters (`core.services`):** Callers obtain services through `get_<service_name>_service()` helpers defined in [`core/services/__init__.py`](./__init__.py) (for example `get_email_service()`, `get_sms_service()`, `get_payment_service()`, `get_ocr_service()`).
- **Avoid `SINGLETON_IMPORT` for services:** Do **not** declare services inside app `app_settings.py` using `SettingsType.SINGLETON_IMPORT`. Services resolve per-tenant `Integration` records, `mock` routing, and provider credentials dynamically via `BaseService.__new__`; caching a service singleton globally in `app_settings` would bypass per-tenant `Integration` and credential state.

## Resolution, Mock Routing & Credentials (`BaseService`)

1. **`SERVICE_KEY` & `__new__` routing:** Each service defines a unique `SERVICE_KEY` matching `Integration.integration_key` when backed by an `Integration` record (e.g. `"email"`, `"sms"`, `"payment"`, `"ocr"`). When instantiated directly or via `get_<name>_service()`, `BaseService.__new__` attempts `Integration.objects.get(integration_key=cls.SERVICE_KEY)`.
   - When found (or explicitly passed via `integration=`), `integration.mock` controls whether the live service or its `Mock<Name>Service` subclass is returned (unless overridden by `mock=` in constructor kwargs), and `self.credentials` is derived automatically from `integration.credentials`.
   - If the `Integration` record does not exist (or the DB is unavailable), it falls back to `mock=kwargs.get("mock", True)` and returns `Mock<Name>Service` when a mock class is registered.
2. **Mock services always use mock backends:** Concrete `Mock*Service` implementations always delegate to local mock/console backends (such as `CoreConsoleEmailBackend`, `ConsoleSMSBackend`, `ConsolePaymentBackend`) and never perform external network I/O or consume live credentials.
3. **Dataclass schemas (`contracts.py`) & service attributes:** Every service publishes its explicit `@dataclass` Input and Output schemas inside `contracts.py` and binds `INPUT_CONTRACT`, `OUTPUT_CONTRACT`, and `LOG_ADAPTER` on the service class so callers only need to import `get_<service_name>_service()` (and can swap contracts/adapters when overriding a service).
4. **Log adapter template (`adapters.py`):** Every service declares a `<ServiceName>ServiceLogAdapter` abstract base class (and a default no-op adapter when optional). Domain apps implement concrete subclasses to persist logs (e.g. via `queue_task()`) without coupling service logic to DB log models.
5. **Provider backends (`backends/`):** When a service delegates transport or provider calls across swappable drivers (Email, SMS, Payments), those backends live alongside the service under `core/services/<service_name>/backends/`.
6. **Tests:** Unit and contract tests live inside `core/services/<service_name>/tests/`; end-to-end app workflows live inside `core/tests/<app>/`.

## How to Add a New Service

1. Create `core/services/<service_name>/` with:
   - `__init__.py` exporting the public service, mock class (if applicable), contracts, and adapter template.
   - `contracts.py` defining `@dataclass` Input and Output schemas.
   - `adapters.py` defining `<ServiceName>ServiceLogAdapter(BaseServiceLogAdapter)` (and a default no-op adapter if helpful).
   - `backends/` (optional) housing the abstract backend interface and concrete provider drivers when the service supports multiple transport backends.
   - `service.py` implementing subclasses of `BaseService` with a unique `SERVICE_KEY` (and `MOCK_SERVICE_CLASS` when external I/O exists) using zero `core.apps.*` imports.
   - `tests/` (with `__init__.py` and `test_<service_name>.py`) testing happy paths, mock routing, credentials extraction, validation errors, and adapter hooks.
2. Export `get_<service_name>_service()` in [`core/services/__init__.py`](./__init__.py) and add a row to **Available Services** below.
3. Call `get_<service_name>_service()` from consuming apps (instead of `app_settings` `SINGLETON_IMPORT`) and implement concrete `<ServiceName>ServiceLogAdapter` subclasses inside the consuming app.

## Available Services

| Service | Getter | Service Key | Contracts | Log Adapter Template |
| :--- | :--- | :--- | :--- | :--- |
| **Base** | — | — | Shared `BaseService` (`__new__` routing & creds) | `BaseServiceLogAdapter` |
| **OCR** | `get_ocr_service()` | `ocr` | `OCRInput`, `OCRResult`, `DocumentData` | `OCRServiceLogAdapter` |
| **Email** | `get_email_service()` | `email` | `EmailInput`, `EmailOutput` | `EmailServiceLogAdapter` |
| **SMS** | `get_sms_service()` | `sms` | `SMSInput`, `SMSOutput` | `SMSServiceLogAdapter` |
| **Payments** | `get_payment_service()` | `payment` | `PaymentChargeInput`, `PaymentChargeOutput`, `PaymentRefundInput`, `PaymentRefundOutput` | `PaymentServiceLogAdapter` |
| **OTP** | `get_otp_service()` | `otp` | `OTPSendInput`, `OTPSendOutput`, `OTPVerifyInput`, `OTPVerifyOutput` | `OTPServiceLogAdapter` |
| **OTP Lockout** | `get_otp_lockout_service()` | `otp_lockout` | `LockoutTargetSpec`, `LockoutAttemptInput`, `LockoutAttemptOutput`, `UnlockInput`, `UnlockOutput` | `OTPLockoutServiceLogAdapter` |
