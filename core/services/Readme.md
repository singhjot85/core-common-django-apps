# Core Services (`core.services`)

Standalone, domain-agnostic operational services usable from any core app or host project without coupling to specific domain models.

## Purpose & Boundaries

- **What services do:** Encapsulate operational workflows (OCR extraction, Email/SMS/Payment dispatch, OTP generation/verification, OTP/auth attempt lockout) behind typed `@dataclass` Input/Output contracts and optional `<ServiceName>ServiceLogAdapter` persistence hooks.
- **Zero app coupling:** Modules inside `core/services/` never import from `core.apps.*`. App-specific database models (`OTPLog`, `EmailLog`, `SMSLog`, `PaymentLog`, `CustomerIdentification`, `User`), templates, and `Integration` rows are injected by callers or implemented in app-side adapters.
- **Swappability via `app_settings`:** Apps expose their active service class or singleton via `core.utils.app_settings.Settings` using `SettingsType.DEFERRED_IMPORT` (returns imported class) or `SettingsType.SINGLETON_IMPORT` (returns cached singleton object).

## Contract Rules

1. **Dataclass schemas (`contracts.py`):** Every service publishes its explicit `@dataclass` Input and Output schemas inside `contracts.py`.
2. **Log adapter template (`adapters.py`):** Every service declares a `<ServiceName>ServiceLogAdapter` abstract base class (and a default no-op adapter when optional). Domain apps implement concrete subclasses to persist logs (e.g. via `queue_task()`) without coupling service logic to DB log models.
3. **Provider backends (`backends/`):** When a service delegates transport or provider calls across swappable drivers (Email, SMS, Payments), those backends live alongside the service under `core/services/<service_name>/backends/`.
4. **Stateless singletons:** Services intended for `SettingsType.SINGLETON_IMPORT` hold no mutable tenant/request state on `self`.
5. **Tests:** Unit and contract tests live inside `core/services/<service_name>/tests/`; end-to-end app workflows live inside `core/tests/<app>/`.

## How to Add a New Service

1. Create `core/services/<service_name>/` with:
   - `__init__.py` exporting the public service, contracts, and adapter template.
   - `contracts.py` defining `@dataclass` Input and Output schemas.
   - `adapters.py` defining `<ServiceName>ServiceLogAdapter(BaseServiceLogAdapter)` (and a default no-op adapter if helpful).
   - `backends/` (optional) housing the abstract backend interface and concrete provider drivers when the service supports multiple transport backends.
   - `service.py` implementing the service logic using zero `core.apps.*` imports.
   - `tests/` (with `__init__.py` and `test_<service_name>.py`) testing happy paths, validation errors, adapter hooks, and edge cases.
2. Register the new service in the **Available Services** table below.
3. Wire it in consuming apps via `app_settings.py` (`DEFERRED_IMPORT` or `SINGLETON_IMPORT`) and implement concrete `<ServiceName>ServiceLogAdapter` subclasses inside the consuming app.

## Available Services

| Service | Path | Input / Output Contracts | Log Adapter Template | Status |
| :--- | :--- | :--- | :--- | :--- |
| **Base** | [`core/services/base.py`](./base.py) | Shared base interfaces | `BaseServiceLogAdapter` | Active |
| **OCR** | [`core/services/ocr/`](./ocr/) | `OCRInput`, `OCRResult`, `DocumentData` | `OCRServiceLogAdapter` | Active |
