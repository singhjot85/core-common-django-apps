# Core Services (`core.services`)

Standalone, domain-agnostic operational services usable from any core app or host project without coupling to specific domain models.

## Purpose & Boundaries

- **What services do:** Encapsulate operational workflows (OCR extraction, Email/SMS/Payment dispatch, OTP generation/verification, OTP/auth attempt lockout) behind typed `@dataclass` Input/Output contracts.
- **Log persistence:** Services pass selected fields and a registry key to `queue_service_log()`. One Celery task writes ordinary logs through `ServiceLogModelMixin`; OTP verification overrides the model hook to update a prior send record. Callers do not construct log adapters.
- **Central service getters (`core.services`):** Callers obtain services through `get_<service_name>_service()` helpers defined in [`core/services/__init__.py`](./__init__.py) (for example `get_email_service()`, `get_sms_service()`, `get_payment_service()`, `get_ocr_service()`).
- **Avoid `SINGLETON_IMPORT` for services:** Do **not** cache service instances in app settings. An explicitly selected provider, its credentials, and mock routing can differ for each call and tenant.

## Resolution, Mock Routing & Credentials (`BaseService`)

1. **Explicit provider selection:** A service has no fixed provider key. `BaseService` saves the supplied `integration` argument on `_integration`. A string key such as `twilio.sms` resolves to an active provider record in the current tenant schema; callers may also pass a model instance. Without an integration argument, no provider record is queried.
   - The selected record's `mock` flag controls live or mock routing unless `mock=` overrides it. Linked credentials populate `self.credentials`. A missing or inactive explicitly selected provider raises an error.
   - With no provider selected, email, SMS, and payment services use their configured backend. An explicit `mock=True` selects a mock service when one is available.
2. **Mock services always use mock backends:** Concrete `Mock*Service` implementations always delegate to local mock/console backends (such as `CoreConsoleEmailBackend`, `ConsoleSMSBackend`, `ConsolePaymentBackend`) and never perform external network I/O or consume live credentials.
3. **Dataclass schemas (`contracts.py`) & service attributes:** Every service publishes explicit input and output contracts. Callers obtain the service through `get_<service_name>_service()`.
4. **Generic logging (`logging.py`, `tasks.py`):** `queue_service_log()` publishes after commit with schema-aware task routing. Registered models create ordinary rows through `ServiceLogModelMixin`; models can override the hook for updates.
5. **Provider backends (`backends/`):** Email and SMS services read defaults from `CommunicationsSettings`; payments read `IntegrationsPaymentsSettings`. A call may supply `backend_class` to override the live backend. Mock services always use their mock backend.
6. **Tests:** Unit and contract tests live inside `core/services/<service_name>/tests/`; end-to-end app workflows live inside `core/tests/<app>/`.

## How to Add a New Service

1. Create `core/services/<service_name>/` with:
   - `__init__.py` exporting the public service, mock class (if applicable), and contracts.
   - `contracts.py` defining `@dataclass` Input and Output schemas.
   - `backends/` (optional) housing backend interfaces and local console or mock implementations. Provider-specific drivers belong in `core.apps.integrations.providers`.
   - `service.py` implementing subclasses of `BaseService` with `MOCK_SERVICE_CLASS` when external I/O exists.
   - `tests/` (with `__init__.py` and `test_<service_name>.py`) testing happy paths, mock routing, credentials extraction, validation errors, and queued logs.
2. Export `get_<service_name>_service()` in [`core/services/__init__.py`](./__init__.py) and add a row to **Available Services** below.
3. Call `get_<service_name>_service()` from consuming apps. For persistent logs, register a domain log model with the service log registry and pass only its selected fields to the generic task.

## Available Services

| Service | Getter | Contracts | Default log key |
| :--- | :--- | :--- | :--- |
| **Base** | — | Shared `BaseService` (`__new__` routing & credentials) | — |
| **OCR** | `get_ocr_service()` | `OCRInput`, `OCRResult`, `DocumentData` | None |
| **Email** | `get_email_service()` | `EmailInput`, `EmailOutput` | `communications.emaillog` |
| **SMS** | `get_sms_service()` | `SMSInput`, `SMSOutput` | `communications.smslog` |
| **Payments** | `get_payment_service()` | `PaymentChargeInput`, `PaymentChargeOutput`, `PaymentRefundInput`, `PaymentRefundOutput` | None; can opt into `payments.paymentlog` when installed |
| **Auth Lockout** | `get_auth_lockout_service()` | `AuthLockoutAttemptInput`, `AuthLockoutAttemptOutput`, `AuthUnlockInput`, `AuthUnlockOutput` | None (used by password/non-OTP auth flows) |
| **OTP** | `core.services.otp`: `get_send_otp_service()`, `get_verify_otp_service()`, `get_lockout_otp_service()` | `SendOTPInput`, `SendOTPOutput`, `OTPVerifyInput`, `OTPVerifyOutput`, `LockoutAttemptInput`, `LockoutAttemptOutput`, `UnlockInput`, `UnlockOutput` | None; users task supplies `users.otplog` (append-only via `reference_id`) |
| **OTP Lockout (legacy)** | `get_otp_lockout_service()` | `LockoutTargetSpec`, `LockoutAttemptInput`, `LockoutAttemptOutput`, `UnlockInput`, `UnlockOutput` | None (kept until callers migrate to `core.services.otp`) |
