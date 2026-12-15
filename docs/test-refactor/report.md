# Core Submodule Test Coverage & Standards Audit Report

**Scope:** `core/` (`core/apps/`, `core/services/`, `core/libraries/`, `core/config/`, `core/utils/`, `core/templates/`, `core/exceptions.py`), `core/tests/`, `sample_project/tests/`, and test tooling/CI.
**Reference standards:** `AGENTS.md` and `.agents/skills/backend-pytest/SKILL.md`.

---

## 1. Executive Summary

- **File footprint:** ~346 Python source files in `core/` vs. 64 test files (58 in `core/tests/`, 5 in `core/libraries/*/tests/`, 1 in `core/services/tests/`, plus service-level tests under `core/services/*/tests/`).
- **Strong areas:** `core/services/` (`base`, `email`, `sms`, `payments`, `otp`, `otp_lockout`), `core/libraries/admin_settings/`, `core/libraries/app_resolver/`, `core/libraries/swappable_settings/`, `core/config/logging/`, `core/config/middlewares/`, `core/config/api_exception_handler.py`, and `ruff` (`PT` pytest-style rules pass with 0 errors).
- **Critical coverage gaps:** `core/utils/tasks.py` (`queue_task()`), `core/apps/invoices/` (most views, serializers, and DB models), `core/apps/tenants/` (views, serializers, managers, receivers, end-to-end schema provisioning), `core/apps/integrations/payments/` (`PaymentLog`, `log_payment_dispatch`), `core/services/ocr/engine.py`, `core/utils/dirtyfields/`, `core/utils/serializers/`, and tenant-isolation / permission / `on_commit` tests across apps.
- **Top convention & tooling gaps:** Over-mocking ORM/models/transactions instead of using `@pytest.mark.django_db` + `factory_boy`, raw `.objects.create()` calls, concrete model imports, missing per-app `conftest.py` and docstrings, broken `make tf` and `make ms` targets in `scripts/common.mk`, no CI workflow, and no coverage configuration in `pyproject.toml`.

---

## 2. Test Coverage Mapping

### 2.1 `core/apps/`

| App | Covered | Partial / Thin | Zero Coverage |
| --- | --- | --- | --- |
| `crm` | `models_abstract`, `managers`, `api/serializers`, `api/views`, `adapters/user_creation_adapter.py` | `tasks.py` & `app_settings.py` (mocked in `test_ocr.py`), `adapters/ocr_log_adapter.py` (0 assertions), `fixtures/seeder.py` (metadata only) | `admin.py`, `adapters/serializers.py`, tenant isolation, permissions |
| `users` | `models_abstract`, `api/serializers/*`, `api/views`, `api/template_views`, `app_settings`, `services/social/*`, `utils.py` | `adapters.py`, `tasks.py`, `signals.py` (heavily mocked in `test_services.py` / `test_models.py`) | `managers.py` (dedicated tests), `admin.py` |
| `invoices` | — | `models_abstract/*` (no DB tests for `Invoice`, `InvoiceParty*`, `InvoiceItem*`, `Organization*`), `api/views.py` (delete-blocked only), `api/serializers.py` (2 serializers only) | `api/views.py` CRUD/actions, remaining `api/serializers.py`, `fixtures/seeder.py`, `admin.py`, tenant isolation, permissions |
| `tenants` | — | `models_abstract.py` (`TenantBrandingAsset` only), `fixtures/seeder.py` (`ConfigurationSeeder`), `tasks.py` (mocked `Tenant` / signature only) | `api/views.py`, `api/serializers.py`, `managers.py`, `recievers.py`, `app_settings.py`, `admin.py` (beyond registration) |
| `scheduling` | `beat/database_scheduler.py`, `models_abstract.py` (`PeriodicTaskConfig`), `celery/tenant_aware.py` | `admin.py` (site registration only) | `celery/app.py` (beyond `build_tracer` smoke check), `fixtures/seeder.py` |
| `integrations` | `models_abstract.py`, `utils.py` | — | `admin.py`, `app_settings.py` |
| `integrations/email` | `tasks.py`, `utils.py` | `models_abstract.py` (`EmailTemplate`, `EmailLog` — no failure/edge tests) | `adapters.py`, `admin.py`, `app_settings.py` |
| `integrations/sms` | `tasks.py`, `utils.py` | `models_abstract.py` (`SMSTemplate`, `SMSLog`) | `adapters.py`, `admin.py`, `app_settings.py` |
| `integrations/payments` | `utils.py`, `adapters.py` | — | `models_abstract.py` (`PaymentLog`), `tasks.py` (`log_payment_dispatch` execution), `factories.py` (missing), `admin.py`, `app_settings.py` |

### 2.2 `core/services/`

| Service | Status | Notes |
| --- | --- | --- |
| `base` | Covered | `core/services/tests/test_base.py` |
| `email` | Covered | `core/services/email/tests/test_email.py` (SendGrid SDK mocked at boundary) |
| `sms` | Covered | `core/services/sms/tests/test_sms.py` (Twilio client mocked at boundary) |
| `payments` | Covered | `core/services/payments/tests/test_payments.py` |
| `otp` | Covered | `core/services/otp/tests/test_otp.py` |
| `otp_lockout` | Covered | `core/services/otp_lockout/tests/test_otp_lockout.py` |
| `ocr` | **Partial** | `validators`, `sanitizer`, `classifier`, `parsers/*`, `service`, `contracts`, `adapters` covered; **`engine.py` has 0 direct tests** (mocked via `extract_text` in `core/services/ocr/tests/test_ocr.py:256-304`) |

### 2.3 `core/libraries/`, `core/config/`, `core/utils/`, `core/templates/`, `core/exceptions.py`

| Area | Covered | Partial / Thin | Zero Coverage |
| --- | --- | --- | --- |
| `libraries/admin_settings` | `admin_stats/*`, `quick_actions/*`, `dashboard.py`, `mixins/read_only.py`, `sites.py`, `signals.py` | `models_abstract.py`, `models.py` (only via factory in `test_read_only_mixin.py`) | `deprecated/readonly.py` |
| `libraries/app_resolver` | `bundles.py`, `dependencies.py`, `exceptions.py`, `resolver.py` | — | — |
| `libraries/seeder` | `seeder.py`, `fields.py`, `exceptions.py`, `loaders/static.py`, `methods/*`, `runner.py`, `registry.py`, `views.py`, `admin.py`, `management/commands/*` | `loaders/base.py` (indirect), `runner.py` & commands (heavily mocked) | `recievers.py` |
| `libraries/swappable_settings` | `base_settings.py`, `errors.py`, `interface_types.py`, `lazy_objects/*`, `types/{base,configurations,settings}.py` | `admin.py` (`parse_fieldset_meta` only), `models_abstract.py` (`get_configuration`/caching/validation untested) | `types/constance.py` |
| `config/` | `api_exception_handler.py`, `logging/*`, `middlewares/*` | `urls/` (`api_public_urls.py`, `api_urls.py`, `template_urls.py` lack route tests) | — |
| `utils/` | `autodiscovery.py`, `datatypes/*`, `error_handling/content_masking.py`, `routers.py`, `views/*`, `models/version.py` (mocked) | `checks.py` (`is_multi_tenant` untested), `validators.py` (`validate_file_extension` only), `jinja2/*` (`globals/urls.py` untested), `generators/username.py` & `registry/*` & `models/soft_delete.py` (indirect only) | `tasks.py` (`queue_task`), `dirtyfields/*`, `serializers/*`, `dates.py`, `file_handling.py`, `strings.py`, `database.py`, `models/{abstracts,helpers,model_bases,versioning,base_models/log_base}.py` |
| `templates/` | `components/micros/*.jinja`, `components/cards/*.jinja`, `views/auth_view.jinja` | — | — |
| `exceptions.py` | `InvalidTypeError`, `CycleError`, `RegistryException`, `CoreException`, `CoreValidationException` | `ObjectNotFound` (`_build_message()`, `_get_model_name()` untested) | `SeederException`, `ObjectCreatorException` |

---

## 3. Gaps in Testing Conventions & Standards

### 3.1 `AGENTS.md` Rule Violations

1. **Rule 15 (Use `factory_boy` factories, never raw `.objects.create()`):**
   - `core/tests/users/test_serializers.py:440, 446, 464, 482` (`User.objects.create_user(...)`, `Customer.objects.create(...)`).
   - `core/tests/scheduling/test_schedulers.py:75-275` (20+ `IntervalSchedule.objects.create`, `PeriodicTask.objects.create`, `PeriodicTaskConfig.objects.create` calls).
   - `core/libraries/seeder/tests/test_fixture_management_view.py:271` (`CustomerPreferenceType.objects.update_or_create(...)`).
   - `core/apps/integrations/payments/factories.py` does not exist.
2. **Rule 1 (Resolve models via `get_*_model()`, never concrete imports):**
   - `core/tests/invoices/test_views.py:12` imports `InvoiceAddress, InvoiceItemEntry` directly from `core.apps.invoices.models`.
   - `core/libraries/swappable_settings/tests/test_app_settings_library.py:20` imports `Configuration` directly from `core.libraries.swappable_settings`.
3. **Section 9 (Known gaps still open):**
   - **Tenant isolation:** Only `tenants/test_branding_assets.py`, `scheduling/test_schedulers.py`, and `users/test_serializers.py` test schema isolation. Zero tenant-isolation tests exist for `crm`, `invoices`, `integrations*`, or `users` tenant APIs.
   - **`on_commit` / `queue_task()`:** `captureOnCommitCallbacks` is never used in any test; `queue_task` has zero direct unit tests and is mocked at every call site.

### 3.2 `backend-pytest` Skill Violations

1. **Over-mocking ORM, models, transactions, and internal services:**
   - `core/tests/users/test_models.py:120-228` mocks `User.objects.*` and `DeletionTrackingModel` instead of using `@pytest.mark.django_db`.
   - `core/tests/users/test_services.py`, `test_views.py`, `test_serializers.py` heavily mock `User.objects`, `OTPLog.objects`, `SocialAccount.objects`, `get_otp_service`, and `queue_task`.
   - `core/tests/utils/test_version_models.py:121-376` mocks `get_dirty_fields`, `instance.save`, `qs.get_or_create`, `select_for_update`, and `transaction.atomic`.
   - `core/libraries/seeder/tests/test_runner.py:154-228` and `core/tests/configurations/test_commands.py:146-285` mock `transaction.atomic`, `core_schema_context`, `open`, and `Tenant` instead of using DB + `TenantFactory` + `tmp_path`.
   - `core/tests/config/test_middlewares.py:151-374` patches `REQUEST_LOGGER.info` / `PERF_LOGGER.debug` instead of using `caplog`.
   - Multiple tests assert only `mock.assert_called_once()` without verifying DB state or response (`integrations_payments/test_models.py:59`, `scheduling/test_schedulers.py:190-194`, `test_celery_tasks.py:59-82`, `users/test_services.py:403-412`).
2. **Missing permission / role coverage:**
   - No `test_permissions.py` in any app; `crm/test_views.py`, `invoices/test_views.py`, and `users/test_views.py` do not test anonymous, wrong-user, or staff access boundaries.
3. **Layout, fixtures & package structure:**
   - Missing `__init__.py` in `core/tests/admin_settings/` and `core/tests/templates/`.
   - Split test locations: `seeder` tests span 4 directories (`core/libraries/seeder/tests/`, `core/tests/seeder/`, `core/tests/configurations/test_commands.py`, `core/tests/admin_settings/test_fixture_management.py`); `swappable_settings` spans 4 locations; `core/tests/test_admin_sites.py` and `core/tests/test_celery_tasks.py` sit at `core/tests/` root.
   - Zero per-app `conftest.py` files under `core/tests/<app>/`. `core/tests/crm/test_views.py:152-553` duplicates an identical `autouse` `setup_fixtures` method 3 times.
   - `setup_method` is used instead of pytest fixtures in `users/{test_auth_lockout,test_services,test_views}.py` and `config/test_middlewares.py`.
4. **Docstrings, grouping, determinism & assertions:**
   - Missing one-line docstrings in `users/test_services.py` (all 36 tests), `scheduling/test_schedulers.py` (all 10), `utils/test_datatypes.py` (all 17), `seeder/test_seeder.py` (19/20), `templates/test_jinja2_templates.py`, `configurations/test_commands.py`, `integrations*/test_models.py`, etc.
   - Un-grouped standalone test functions in `admin_settings/{test_admin_stats,test_cache_actions,test_fixture_management,test_quick_actions}.py`.
   - Non-deterministic `timezone.now().date()` in `core/tests/crm/test_ocr.py:122` and unseeded jitter loop in `core/tests/users/test_auth_lockout.py:58-63`.
   - Zero-assertion test in `core/tests/crm/test_ocr.py:60-70`; duplicate assertion block in `core/tests/crm/test_models.py:368-373`.

---

## 4. Infrastructure & Tooling Gaps

1. **Broken `make` targets in `scripts/common.mk`:**
   - Line 237: `tf: docker-django-pytest` instead of `tf: docker-django-pytest-filter` — `make tf TEST_FILTER=...` runs the entire suite instead of filtering with `-k`.
   - Lines 213–214: `ms: docker-django-migrate` runs `migrate` instead of `migrate_schemas`, and `docker-django-migrate-schemas` misspells `migrate_scheams` with a broken `$(if $(SCHEMA),)` conditional.
2. **Skill vs. Makefile mismatch:**
   - `.agents/skills/backend-pytest/SKILL.md:23, 164` references `backend/tests/` and `make t DIR=<path>`, whereas this repo uses `core/tests/` and `TEST_DIR=<path>`.
3. **Test settings (`core/config/settings/test.py` & `sample_project/config/settings/test.py`):**
   - `EMAIL_BACKEND` is `console.EmailBackend` instead of `locmem.EmailBackend` (prevents asserting on `django.core.mail.outbox`).
   - No SMS test backend setting; `LOGGING` has an unresolved `# TODO` (`core/config/settings/test.py:94-98`).
   - `sample_project/config/settings/test.py:8` reassigns `BASE_DIR` *after* `core/config/settings/base.py` has already evaluated `TEMPLATES_DIR`, `STATIC_ROOT`, `MEDIA_ROOT`, and `PUBLIC_BRANDING_ROOT`.
4. **No CI & no coverage configuration:**
   - No `.github/workflows/` directory — pytest does not run automatically on PRs.
   - `pyproject.toml` has no `pytest-cov` / `[tool.coverage.*]` configuration (though `pytest-cov` is installed in `.venv`), and `testpaths` includes a non-existent `tests` directory.
   - Note: `ruff check core/tests core/libraries sample_project/tests` (including `PT` pytest-style rules) currently passes with **0 errors**.

---

## 5. Recommendations to Improve Test Implementations

1. **Fix tooling and test settings first:**
   - Fix `tf` and `ms` in `scripts/common.mk`.
   - Align `.agents/skills/backend-pytest/SKILL.md` with `TEST_DIR=` and `core/tests/`.
   - Switch `EMAIL_BACKEND` to `locmem.EmailBackend` in `core/config/settings/test.py`.
   - Add `[tool.coverage.run]` / `[tool.coverage.report]` and `pytest-cov` to `pyproject.toml`, and add a GitHub Actions workflow running `pytest` + coverage.
2. **Strengthen `core/tests/conftest.py` and add per-app `conftest.py` files:**
   - Provide shared `api_client`, `auth_client`, `second_tenant` (for tenant-isolation tests), and `capture_on_commit` fixtures in `core/tests/conftest.py`.
   - Add per-app `conftest.py` files (starting with `crm/`, `users/`, `invoices/`) to replace `setup_method` and duplicated `setup_fixtures`.
3. **Replace internal/ORM mocks with real DB + factories:**
   - Convert mocked ORM/transaction tests in `users/test_models.py`, `users/test_services.py`, `users/test_views.py`, `utils/test_version_models.py`, `seeder/test_runner.py`, and `configurations/test_commands.py` to `@pytest.mark.django_db` using `factory_boy` factories, `tmp_path`, and `caplog`.
   - Add `core/apps/integrations/payments/factories.py` and replace raw `.objects.create()` calls in `users/test_serializers.py` and `scheduling/test_schedulers.py`.
   - Replace concrete model imports in `invoices/test_views.py` and `swappable_settings/tests/test_app_settings_library.py` with `get_*_model()`.
4. **Prioritize high-risk coverage gaps:**
   - `core/utils/tasks.py` (`queue_task` schema prefixing, idempotency keys, and `transaction.on_commit` deferral).
   - `core/apps/invoices/` (DB model tests, CRUD/action API views, remaining serializers, permissions, tenant isolation).
   - `core/apps/tenants/` (API views, serializers, managers, `recievers.py`, end-to-end `provision_tenant_schema`).
   - `core/apps/crm/` and `core/apps/users/` permission boundary and tenant-isolation tests.
   - `core/apps/integrations/payments/` (`PaymentLog`, `log_payment_dispatch`) and `core/services/ocr/engine.py`.
5. **Clean up test hygiene and layout:**
   - Add `__init__.py` to `core/tests/admin_settings/` and `core/tests/templates/`.
   - Consolidate scattered `seeder`, `swappable_settings`, and root-level `core/tests/test_*.py` files into consistent per-module folders.
   - Add missing one-line docstrings, group standalone `admin_settings/` functions into `Test<Thing>` classes, freeze time (`freezegun` / `time-machine`) where dates are asserted, and fix the 0-assertion test in `core/tests/crm/test_ocr.py`.
