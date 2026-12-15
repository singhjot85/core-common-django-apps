# Test Suite Refactor & Coverage Backfill — Analysis

**Branch:** `refactor/test-suite-and-coverage`
**Audit report:** `docs/test-refactor/report.md`

## 1. Phase 1 Analysis

- **Input and output:**
  - *Inputs:* Existing test suite (`core/tests/`, `core/libraries/*/tests/`, `core/services/*/tests/`, `sample_project/tests/`), `scripts/common.mk`, `pyproject.toml`, `core/config/settings/test.py`, `AGENTS.md`, and `.agents/skills/{backend-feature-lifecycle,backend-pytest,backend-e2e-test}/SKILL.md`.
  - *Outputs:* Fixed `make` targets (`tf`, `ms`, `cov`), `pyproject.toml` coverage/pytest config, `ruff.toml` docstring enforcement in test dirs, updated `test.py` settings, `.github/workflows/tests.yml` CI, OpenAPI contract snapshot test, backfilled unit/integration tests for `invoices` and `tenants`, and `core/tests/e2e/` flows (starting with `auth`), plus updated `AGENTS.md` and `backend-feature-lifecycle/SKILL.md`.
- **Reuse vs new:**
  - Reuse existing `core/tests/conftest.py` (`provision_test_tenant`, `second_tenant`, `tenant_client`, `other_tenant_client`, `user`, `auth`, `run_on_commit`), `core/tests/utils/test_queue_tasks.py`, and existing `factory_boy` factories (`UserFactory`, `Invoices` factories, `TenantFactory`).
  - New: `core/tests/ruff.toml` (and beside `core/libraries/*/tests/`, `core/services/*/tests/`), `.github/workflows/tests.yml`, `core/tests/e2e/` (`__init__.py`, `conftest.py`, `steps.py`, `test_openapi_snapshot.py`, `test_auth.py`, etc.).
- **Database:** N/A for schema changes — no production models or migrations are modified. Tests run against `pytest_db` with `test_schema` and `other_schema`.
- **Caching, async, cron:**
  - Existing `test.py` uses `LocMemCache`, `MemoryBackend` for Constance, and `CELERY_TASK_ALWAYS_EAGER = True`.
  - Async `queue_task()` paths are verified via `run_on_commit` (`django_capture_on_commit_callbacks`) instead of mocking `queue_task`.
- **Failure policy per case:**
  - Backfill mode (`backend-pytest`): characterize current behavior without altering production code. Any discovered production bug is documented with `@pytest.mark.xfail(strict=True, reason="...")` and reported.
  - E2E / OpenAPI snapshot: if an existing e2e test or OpenAPI snapshot fails during a refactor, stop and report rather than changing the test to hide a behavior change.
- **Retries:** N/A (test infrastructure and tests only).
- **Logging:** N/A (test suite only; middleware/logger tests should use `caplog` instead of patching logger methods).
- **Tenancy:**
  - `provision_test_tenant` (`test_schema`, `test.localhost`) and `second_tenant` (`other_schema`, `other.localhost`) are already in `core/tests/conftest.py`.
  - `ALLOWED_HOSTS` in `core/config/settings/test.py` must include `"test.localhost"` and `"other.localhost"` so `tenant_client` and `other_tenant_client` requests pass Django's `CommonMiddleware` host validation.
  - Tenant-scoped backfill (`invoices`) and `tenants` tests must include cross-tenant isolation assertions.
- **Data:** N/A (uses factories in tests, no new production fixtures or dev seed JSON).
- **Settings:**
  - `core/config/settings/test.py`: switch `EMAIL_BACKEND` to `"django.core.mail.backends.locmem.EmailBackend"` (for `mailoutbox`), extend `ALLOWED_HOSTS` with `"test.localhost"` and `"other.localhost"`, and configure test/fake backends for SMS, payments, and OCR where applicable.
- **Libraries vs utils:** N/A (no new library or util modules).
- **Backup need:** N/A for `make db-dump` (no schema migrations or dev DB mutations; tests run in `pytest_db`).
- **Docs impact:**
  - Update `AGENTS.md` sections 7 & 9.
  - Update `.agents/skills/backend-feature-lifecycle/SKILL.md` Phases 3 & 4.
  - Keep `docs/test-refactor/analysis.md` updated in place per phase.

## 2. Phased Execution Plan (1 Phase = 1 Commit)

1. **Phase 1 (Tooling, Settings, CI & Docs):**
   - Fix `tf`, `ms`, and add `cov` in `scripts/common.mk`.
   - Update `pyproject.toml` (`testpaths`, `markers`, `[tool.coverage.*]`) and add `pytest-cov` if needed in `pyproject.toml`.
   - Add `ruff.toml` (`D102`, `D103`) to `core/tests/`, `core/libraries/*/tests/`, and `core/services/*/tests/` (verify whether existing tests fail `D102`/`D103` before/after).
   - Update `core/config/settings/test.py` (`EMAIL_BACKEND`, `ALLOWED_HOSTS`, fake backends).
   - Add `.github/workflows/tests.yml`.
   - Update `AGENTS.md` (§7, §9) and `.agents/skills/backend-feature-lifecycle/SKILL.md` (Phases 3 & 4).
   - Include user's already-started `conftest.py`, `test_queue_tasks.py`, `backend-pytest/SKILL.md`, `backend-e2e-test/SKILL.md`, and `docs/test-refactor/`.
2. **Phase 2 (OpenAPI Snapshot & `tenants` Backfill):**
   - Add `core/tests/e2e/` package (`__init__.py`, `conftest.py`, `steps.py`, `ruff.toml`) + OpenAPI contract snapshot test (`test_openapi_snapshot.py` + `openapi_snapshot.json`).
   - Run coverage on `core/apps/tenants/` and backfill API views, serializers, managers, `recievers.py`, and `provision_tenant_schema` per `backend-pytest` backfill mode.
   - *(Note: `core/apps/invoices/` and `core/apps/integrations/payments/` are intentionally excluded from backfill — `invoices` is being replaced and `payments` is a POC shim.)*
3. **Phase 3 (E2E Flows — starting with Auth):**
   - Build `core/tests/e2e/test_auth.py` (password login, token refresh, current user, logout, OTP with lockout/unlock), followed by tenant provisioning and CRM flows.

## 3. Open Points & Recommendations

1. **Existing tests vs `D102`/`D103` (`ruff.toml`):** Many existing test files lack docstrings (noted in `report.md`). Adding `extend-select = ["D102", "D103"]` immediately will cause `pre-commit` / CI `ruff` to fail on untouched test files unless we either (a) scope `D102`/`D103` to `core/tests/e2e/` first or (b) add docstrings to existing tests as a dedicated cleanup commit.
   - *Recommendation:* Start with `D102`/`D103` in `core/tests/e2e/ruff.toml` (or add `D102`/`D103` to `core/tests/ruff.toml` and fix existing missing docstrings in a dedicated cleanup phase before enabling CI `pre-commit`).
2. **`pytest-cov` in `pyproject.toml`:** `pytest-cov` is installed in `.venv` but not declared in `pyproject.toml`.
   - *Recommendation:* Add `pytest-cov` to `[project.dependencies]` or `[project.optional-dependencies].dev` in `pyproject.toml` so `make cov` works in fresh Docker/CI builds.
3. **`core/services/email` vs Django `EMAIL_BACKEND`:** `core/config/settings/base.py:369` sets `EMAIL_BACKEND = "core.services.email.backends.console.CoreConsoleEmailBackend"`. Switching `test.py` to `django.core.mail.backends.locmem.EmailBackend` works if `core.services.email` uses Django's email backend or `django.core.mail`; we should verify how `core.services.email` dispatches in tests when implementing Phase 1.
