---
name: backend-pytest
description: Load before writing, changing or running any pytest test for Django/DRF backend code - after finishing a model, view, serializer, util, service or task, for bug regression tests, to backfill coverage on existing code, or to characterize code before a refactor. Covers layout, factories, tenancy and on_commit testing, what to mock, coverage and make-target runs. Cross-app flows through the API belong to backend-e2e-test.
---

# Backend pytest

Tests prove real behaviour through real workflows, fail for one clear reason, and are easy to read when they break. Fewer realistic tests beat many tests that only check mocks.

Paths, make targets and fixture names come from the repo's `AGENTS.md` and its existing `tests/conftest.py`. Mirror the existing layout; do not invent one.

## Pick the mode

| Mode | When | Start with |
| --- | --- | --- |
| A. New or changed code | after a model/view/serializer/util/service/task | read the code, list the cases (see "What to cover") |
| B. Bug regression | fixing a bug | write the test first; it must fail on the pre-fix code |
| C. Backfill | the user asks for coverage, or you touch untested code | see "Backfill mode" |
| D. Pre-refactor | before restructuring a module | backfill the module, then add flows via `backend-e2e-test` |

## Workflow
1. Read the code under test: inputs, outputs, side effects, permissions, failure cases.
2. Read the app's existing `conftest.py`, fixtures and factories. Reuse them.
3. Write the tests, run the narrowest make target, then the whole app folder.
4. **Prove each test can fail** (see below).
5. If a test fails because the code is wrong, tell the user. Never bend a test to pass a bug.

## Layout
- Mirror the source: one folder per app, `test_<source_module>.py` (`test_models.py`, `test_views.py`, `test_serializers.py`, `test_services.py`, `test_tasks.py`, `test_utils.py`, `test_permissions.py`).
- Every test directory has an `__init__.py` (the project uses pytest's default import mode, so same-named test files need packages).
- Shared fixtures: exactly `conftest.py`. Per-app fixtures in the app's `conftest.py`, cross-app in `tests/conftest.py`, single-file fixtures in that file.
- Do not scatter one module's tests across several locations.

## Structure and naming
- Group related tests in `Test<Thing>` classes; no `__init__` on test classes.
- Name: `test_<action>_<condition>_<expected>`. One behaviour per test.
- Arrange / Act / Assert, blank line between parts.
- One-line docstring on every test (scenario and result). See `backend-doc-string`.
- No dependence on order or on other tests. Each test builds its own data.
- Use fixtures, not `setup_method`.

## Setup: factories, fixtures, database
- Mark DB tests `@pytest.mark.django_db` (on the class when all need it).
- Create objects with `factory_boy` factories from `core/apps/<app>/factories.py`. Never raw `Model.objects.create(...)` or `create_user(...)`. If a factory is missing, add it, resolving models through `get_<model>_model()`.
- Override only the fields the test cares about: `CustomerFactory(status="inactive")`.
- Never mock the ORM, models, querysets or serializers. Use the real test database.
- Resolve models with the app getters, never concrete imports.

## Tenancy
- DB tests already run inside the test tenant's schema (autouse fixture). Do not create schemas inside tests; tenants are provisioned once per session.
- Any tenant-scoped feature needs an **isolation test**: create data as tenant A, assert tenant B cannot see it (list excludes it, detail returns 404). Use `second_tenant` / `other_tenant_client`.
- After a request, the DB connection can be left on that request's tenant. For ORM assertions after cross-tenant requests, wrap them in `schema_context(...)` or assert through the API.
- Celery tasks receive the schema name explicitly. Eager test mode runs the task body in the caller's process, so it does **not** prove header propagation; that needs a targeted test of `TenantAwareTask`.

## Async work and `on_commit`
`queue_task()` defers dispatch to transaction commit. The DB test transaction never commits, so the dispatch never fires unless you capture it.

```python
def test_signup_queues_otp(self, tenant_client, run_on_commit):
    """Signing up dispatches the OTP task after commit."""
    with run_on_commit() as callbacks:
        response = tenant_client.post(url, payload, format="json")

    assert response.status_code == 202
    assert len(callbacks) == 1
```
- Do not mock `queue_task`. Run callbacks (Celery is eager in tests) and assert the effect: row written, message in `mailoutbox`.
- Rollback case: a task queued inside a rolled-back `atomic()` must not dispatch (`callbacks == []`).

## What to mock
Only things outside the process: external HTTP/APIs, SMS/email/payment gateways, network I/O, disk and storage backends. Prefer a fake at the boundary (a stub returning data, or a fake backend fixture) over `assert_called`.
- Patch where the name is used, not where it is defined.
- Always also assert the visible result (response, DB state, status).
- Never mock your own utils, services, serializers, managers, `transaction.atomic`, or schema context.
- Logs: `caplog`. Files: `tmp_path`. Email: `mailoutbox`. Query counts: `django_assert_max_num_queries`.
- Time: freeze with `time-machine`. Seed any randomness. No real clock, network or sleeps.

## What to cover
Happy path; validation failures (bad, missing, boundary); permissions (anonymous, wrong user, right user, staff); not-found and wrong-state; edge cases (empty, None, duplicates, max sizes); side effects (rows, status transitions, tasks queued); tenant isolation; soft delete behaviour where the model is soft-deletable. Do not test Django or DRF themselves.

## Per file type
- **Models:** methods, properties, constraints, `clean`/`save`, managers, transitions (invalid ones raise).
- **Views:** `APIClient`, `force_authenticate` unless testing auth. Assert status, body shape, DB state. Cover every status in the view's docstring.
- **Serializers:** valid passes; one failing case per rule, check the error key; read-only fields ignored.
- **Utils/services:** direct in/out, `parametrize` for data tables; services also check a mid-way failure saves nothing.
- **Tasks:** the effect, safe to run twice if meant to be idempotent, and the failure path.
- **Permissions:** one test per role per allowed and denied outcome.

## Prove the test can fail
After a new test passes, break the behaviour it protects (delete the line, flip the condition), confirm it fails for the expected reason, then restore. A regression test must fail against the pre-fix code. A test that cannot fail is deleted. Banned: zero assertions, `assert_called_once()` as the only assertion, `assert True`.

## Backfill mode
1. Run coverage on the target module only (command in AGENTS.md).
2. Rank gaps by risk: money and totals, auth/OTP, permissions, tenancy, async dispatch, state transitions, then the rest. Skip admin registrations and pure declarations.
3. Characterize **current** behaviour. Do not change production code in a backfill pass.
4. If you find a bug, do not fix it. Write the test for the correct behaviour with `@pytest.mark.xfail(strict=True, reason="<what is wrong>")` and report it.
5. Report coverage before and after for the module.

## Running tests
Use the make targets from AGENTS.md (`make t`, `make t TEST_DIR=<path>`, `make tf TEST_FILTER=<expr>`), narrowest first, then the app folder. If a target is broken, say so; do not fall back silently to raw `pytest`.

## Checklist
- [ ] Layout, `__init__.py`, `conftest.py` spelling correct
- [ ] Classes, names, one-line docstrings, no `setup_method`
- [ ] Factories and fixtures, `django_db`, no ORM mocks
- [ ] Only boundaries mocked, and the visible result asserted
- [ ] Happy, validation, permission, edge, isolation (if tenant-scoped), on_commit (if async)
- [ ] Deterministic; each test proven able to fail
- [ ] New tests and the surrounding folder pass via make targets