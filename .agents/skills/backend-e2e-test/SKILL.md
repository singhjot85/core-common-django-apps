---
name: backend-e2e-test
description: Load when adding or changing an API-level end-to-end test (several endpoints through APIClient verifying a whole feature), and before and after any large refactor to gate it. Black-box flows over HTTP with real DB, tenancy and on_commit handling, fakes only at external boundaries. Unit-level conventions are in backend-pytest.
---

# Backend end-to-end tests

An e2e test walks a real user flow through the public API and proves the feature works, so a refactor underneath cannot silently break it. Load `backend-pytest` too; its rules still apply.

## Principles
- **Black box.** Talk to the system only through `APIClient`. Assert on status codes and documented response fields. Do not import models, serializers or services to assert. Factories are allowed for setup the API cannot do (the first user, a tenant).
- **Real everything inside, fakes only outside.** Real DB, real tenancy, real Celery in eager mode. Fake only external boundaries: email (`locmem` outbox), SMS, payments and OCR engines, through fake backend/adapter fixtures.
- **Contract stability is the point.** If an existing e2e test must change to make a refactor pass, the refactor changes behaviour. Stop and ask the user.

## Layout and marking
- `tests/e2e/test_<flow>.py`, each file with `__init__.py`, marked `@pytest.mark.e2e` so the suite can be run alone.
- Step helpers in `tests/e2e/steps.py`: small functions like `create_customer(client, **overrides)` that call the API, **assert the expected status**, and return the JSON. A failure then names the step.
- Fakes and flow fixtures in `tests/e2e/conftest.py`.
- One flow per test class. One scenario per test function; steps run in order inside it. Never chain separate tests that depend on each other.

## Clients and tenancy
- `tenant_client`: resolves to the test tenant through its host. `other_tenant_client`: a second tenant for isolation.
- Authenticate by calling the login endpoints **only in the auth flow**. Every other flow authenticates with a fixture (`force_authenticate`) so one auth bug does not fail all flows.
- Every tenant-scoped flow ends with an isolation step: the other tenant gets 404 or an empty list for what was just created.
- Build URLs with `reverse()` and the router basenames, not hardcoded strings. Public-schema routes use their own URL conf.

## Async steps
Wrap any step that queues work in `run_on_commit()`, then assert the observable result (OTP in `mailoutbox`, status changed to `ready`). Never mock `queue_task`.

```python
@pytest.mark.e2e
@pytest.mark.django_db
class TestCustomerOnboardingFlow:
    def test_customer_from_creation_to_verification(self, tenant_client, other_tenant_client, auth, run_on_commit, mailoutbox):
        """Create a customer, add contact details, verify identity, and keep it invisible to another tenant."""
        client = auth(tenant_client)

        customer = steps.create_customer(client)
        steps.add_phone(client, customer["id"])
        with run_on_commit():
            steps.upload_identification(client, customer["id"])
        steps.assert_identification_verified(client, customer["id"])

        steps.assert_customer_hidden(auth(other_tenant_client), customer["id"])
```

## Extra guards that make refactors safer
- `django_assert_max_num_queries` around list endpoints to catch N+1 regressions.
- Response shape assertions on the fields the API documents. A refactor must not drop or rename them.
- The OpenAPI snapshot test (see the test config snippets) catches accidental contract changes across all endpoints at once.

## Flow catalogue (build in this order)
1. **Auth:** password login, token refresh, current user, logout; OTP with lockout and unlock.
2. **Tenant provisioning:** create tenant, domain resolves, a request works, isolation holds.
3. **CRM:** customer, nested phone/email/address, identification upload, OCR (fake engine), verified, soft delete.
4. **Invoices:** billing organization, party, invoice, items, entries, fees, totals, delete rules.
5. **Cross-app:** signup, customer, invoice.

## Refactor gate
1. **Before:** run the e2e suite and the module's tests with coverage restricted to the module being refactored. Everything must pass.
2. List uncovered lines of that module. Add characterization tests (`backend-pytest`, backfill mode) or a flow for what is uncovered. Uncovered code is not protected.
3. Refactor in small commits.
4. **After:** the same suite, **unchanged**, passes. Tests edited in the same PR need a stated reason (behaviour change, not "it failed").
5. Report what was covered and what was not.

## Hosts
Hosts do not run core's e2e tests; they trust core. A host that overrides an app or model, or adds an app, writes its own flows for those parts using these conventions. Do not import core's test modules.

## Checklist
- [ ] `e2e` marker, `__init__.py`, steps helpers assert status
- [ ] Only the API used; only external boundaries faked
- [ ] Async steps wrapped in `run_on_commit()`
- [ ] Isolation step for tenant-scoped flows
- [ ] No test depends on another test