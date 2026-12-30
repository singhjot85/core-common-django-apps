---
slug: billing-apis
tier: L
status: testing
date: 2026-12-31
analysis: docs/billing-apis/analysis.md
readme: core/apps/billing/Readme.md
---
# billing-apis

## Constraints
- "approved" (user approved Tier L plan and decisions D1-D4 in chat on 2026-12-31)
- All endpoints under `/api/billing/`, require authentication, tenant-scoped via `django-tenants` (no tenant filter in code), no hard deletes.
- Never push without explicit user instruction; commit per phase with user approval per `vcs-workflow`.

## Goal
Add tenant-scoped DRF REST APIs for billing parties (and nested tax IDs), tax rates, templates, document series, invoices, and receipts under `/api/billing/`, including idempotent issuance, shared PDF download/rerender endpoints, OpenAPI schemas, and tests.

## Decisions
- D1: Minimal flat-percentage tax calculation helper in `core/apps/billing/services.py` (ROUND_HALF_UP to 2dp, `round_off=0`).
- D2: PDF download returns `302` to `storage.url(...)` for non-local storages and `FileResponse` attachment for local `FileSystemStorage`.
- D3: Receipt creation accepts optional `invoice` UUID, optional client `id` (`200`/`409` idempotency), and rejects duplicate `payment_ref` with `409`.
- D4: Mount `("core.apps.billing.urls", "billing")` in `core_tenant_url_mapping` using `get_api_router_instance()` and `get_nested_api_router_instance()` with standard DRF trailing slashes.
- D5: Explicit query-parameter filtering in `get_queryset()` (no `django-filter` dependency).
- D6: Shared `BaseDocumentViewSet` for invoice and receipt `pdf` and `rerender` actions.
- D7: Disallow PUT/PATCH/DELETE on invoices, receipts, and templates (`405`); reject immutable field updates on tax rate PATCH (`400`); soft-delete parties on DELETE.
- D8: Deterministic idempotency comparison against existing document on client-supplied `id`.

## Design
- `core/apps/billing/Readme.md#flows`
- `core/apps/billing/Readme.md#public-interface`
- `core/apps/billing/Readme.md#rest-api-endpoints-apibilling`

## Reuse
- `core/apps/billing/__init__.py` (swappable model getters)
- `core/apps/billing/schemas.py` (`InvoicePayload`, `ReceiptPayload`, `PartySnapshot`, `TaxLine`, `Totals`, `InvoiceRef`)
- `core/apps/billing/models_abstract.py` (`has_ready_file()`, `needs_render_requeue()`, `enqueue_render_document()`)
- `core/apps/billing/factories.py` (existing model factories)
- `core/utils/routers.py` (`get_api_router_instance()`, `get_nested_api_router_instance()`)
- `core/apps/crm/api/views.py` (`NestedViewSetMixin` pattern)
- `core/config/urls/api/api_path_mapping.py` (`core_tenant_url_mapping`)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `core/apps/billing/services.py` (new) | Party snapshot resolution, flat-percentage tax calculation, atomic idempotent `issue_invoice()` / `issue_receipt()`, and custom billing API exceptions |
| B | `core/apps/billing/api/__init__.py` (new) | Package init for billing API |
| B | `core/apps/billing/api/serializers.py` (new) | DRF serializers for parties, tax IDs, tax rates, templates, series, invoice/receipt read & create (with OpenAPI schemas) |
| B | `core/apps/billing/api/views.py` (new) | ViewSets with explicit filtering, immutability guards, `BaseDocumentViewSet` (`pdf`, `rerender`), and `@extend_schema` docs |
| B | `core/apps/billing/urls.py` (new) | Top-level and nested DRF router registration for billing endpoints |
| B | `core/config/urls/api/api_path_mapping.py` | Register `("core.apps.billing.urls", "billing")` in `core_tenant_url_mapping` |
| C | `core/tests/billing/test_api.py` (new) | Unit/API tests covering auth, CRUD, soft delete, immutable tax rates, method restrictions, idempotency, tax calculation, PDF download states, rerender permissions, and OpenAPI schema generation |
| C | `core/tests/billing/test_api_e2e.py` (new) | E2E flows across party -> tax rate -> series -> template -> invoice -> receipt -> pdf/rerender and tenant isolation |
| D | `core/apps/billing/Readme.md` | Mark `status: verified` and `verified-against` after checking against code |

## E2E flows
- Issue invoice (inline & `party_id` mode) -> verify totals, number, payload, idempotent retry (`200`) / conflict (`409`), and PDF download state transitions (`202` pending -> `ready` serve -> `202` missing file re-queue -> `409` failed) plus staff-only `rerender`.
- Issue receipt linked to invoice -> auto-populated refs, duplicate `payment_ref` returns `409`, PDF download and `rerender`.
- Tenant isolation -> objects created in tenant A are not visible or downloadable from tenant B.

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Sections A & B (`services.py`, `api/`, `urls.py`, `api_path_mapping.py`) | strong |
| tester | Section C (`test_api.py`, `test_api_e2e.py`) | mid |
| docs | Docstring/type audit and Section D (`Readme.md` verification) | cheap |
| reviewer | Read-only review against this file and the Readme design | strong |

## Risks and compatibility
- No migrations or DB mutations; existing billing model interfaces unchanged.
- `drf-spectacular` schema generation must cleanly introspect all billing viewsets and serializers without warnings/errors.
- Ensure `core/apps/billing/services.py` handles concurrent duplicate `id` / `payment_ref` gracefully via `IntegrityError` / atomic blocks.

## Definition of done
- [x] Unit/API tests in `core/tests/billing/test_api.py` (`make t TEST_DIR=core/tests/billing`: 101 passed)
- [x] E2E flows in `core/tests/billing/test_api_e2e.py` (`@pytest.mark.e2e`, passed in suite)
- [x] Tenant isolation test for billing API endpoints in `core/tests/billing/test_api_e2e.py` (`test_tenant_isolation_hides_objects_and_pdfs`)
- [x] Anonymous requests return `401` (`core/tests/billing/test_api.py::TestBillingAuthentication`)
- [x] Invoice and receipt PUT / PATCH / DELETE return `405` (`core/tests/billing/test_api.py`)
- [x] Posting same `id` twice does not create a second invoice (`200` same payload, `409` different payload) (`core/tests/billing/test_api.py::TestInvoiceAPI::test_invoice_idempotency_same_and_conflicting_payload`)
- [x] Tax rate `rate` and other immutable fields cannot be changed through the API (`400`) (`core/tests/billing/test_api.py::TestTaxRateAPI::test_tax_rate_patch_rejects_immutable_fields`)
- [x] Endpoints documented in OpenAPI (`/docs/` schema generates cleanly) (`core/tests/billing/test_api.py::TestBillingOpenAPISchema`)
- [ ] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean)
- [ ] `core/apps/billing/Readme.md` verified against the code: `python scripts/check_docs.py core/apps/billing/Readme.md --phase done`
- [ ] `poetry run pre-commit run --all-files` clean
- [x] `make t TEST_DIR=core/tests/billing` passes (101 passed in 4.76s)

## Not doing
- Data migration from removed `invoices` app.
- Tax regime engine (`india_gst`).
- Draft invoices, voiding, credit notes, quotes, or email tasks.
- UI template changes.

## Handoff notes
<!-- implementer -> tester: -->
- Implemented Section A (`core/apps/billing/services.py`) and Section B (`core/apps/billing/api/`, `core/apps/billing/urls.py`, `core/config/urls/api/api_path_mapping.py`) with 0 `ruff check --config ruff.gate.toml` findings (via Docker `ruff`).
- `TaxRate` PATCH rejects changes to all `BILLING_TAX_RATE_IMMUTABLE_FIELDS` (`issuer`, `name`, `tax_type`, `rate`, `country`, `valid_from`) with `400`; `docs` should align `core/apps/billing/Readme.md` (currently claims `name` is mutable).
- `issue_invoice()` / `issue_receipt()` allocate the series number inside `transaction.atomic()` before final payload validation so `doc.payload["number"]` matches `doc.number`; duplicate client `id` compares canonicalized payload (`200` match, `409` mismatch) and duplicate `payment_ref` returns `409`.
- `BaseDocumentViewSet` handles `pdf` (`302` external storage, `FileResponse` local `FileSystemStorage`, `202` pending/missing-requeue with `Retry-After`, `409` failed) and staff-only `rerender` (`202` failed/missing, `409` ready); `rerender`/missing-file re-queue pass a timestamped `idempotency_key` so prior cache guards do not block re-queuing.
- `drf-spectacular` generates billing endpoints cleanly with zero billing warnings/errors (pre-existing errors/warnings are in `users` and `PhoneTypeEnum`/`status`).
<!-- tester -> docs: -->
- Added `core/tests/billing/test_api.py` and `core/tests/billing/test_api_e2e.py` using `factory_boy` factories only (no production code modified).
- Duplicate party tax-id scheme returns `409 Conflict` as documented in `PartyTaxIdViewSet` (catches `IntegrityError`); the tester prompt mentioned `400`, so `docs` should verify `Readme.md` notes `409`.
- Billing list endpoints return plain JSON arrays (unpaginated), not `{"results": ...}` dicts.
- External storage redirect test patches `doc.document.field.storage` on the instance with a minimal `Storage` stub returning a signed-style URL.
- `make t TEST_DIR=core/tests/billing` passed: 101 passed in 4.76s.
<!-- docs -> reviewer: -->
<!-- reviewer -> orchestrator: -->

## Retro
