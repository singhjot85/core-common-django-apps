---
slug: billing-apis
tier: L
status: approved
date: 2026-12-31
approved-by: user (in chat 2026-12-31)
---
# billing-apis — Analysis

## Goal
Expose tenant-scoped DRF REST APIs under `/api/billing/` for managing parties (and tax IDs), tax rates, templates, document series, invoices, and receipts, including idempotent issuance, asynchronous PDF download/re-render endpoints, and OpenAPI documentation. This closes issue #211 of parent epic #207.

## Context & Reuse
- Models and swappable getters in `core/apps/billing/` (`get_party_model()`, `get_party_tax_id_model()`, `get_tax_rate_model()`, `get_invoice_template_model()`, `get_document_series_model()`, `get_invoice_model()`, `get_receipt_model()`).
- Frozen Pydantic v2 payload schemas in `core/apps/billing/schemas.py` (`InvoicePayload`, `ReceiptPayload`, `PartySnapshot`, `TaxLine`, `Totals`, `InvoiceRef`).
- Async PDF rendering and enqueue helper in `core/apps/billing/models_abstract.py` (`has_ready_file()`, `needs_render_requeue()`, `enqueue_render_document()`) and `core/apps/billing/tasks.py`.
- Router factories `get_api_router_instance()` and `get_nested_api_router_instance()` in `core/utils/routers.py`, and `NestedViewSetMixin` from `rest_framework_nested.viewsets` (same pattern as `core/apps/crm/api/views.py`).
- URL mounting via `core_tenant_url_mapping` in `core/config/urls/api/api_path_mapping.py`.
- Local file streaming pattern from `core/libraries/admin_settings/mixins/file_download.py`.
- `django-filter` is not installed in `pyproject.toml`, so query-parameter filtering is implemented explicitly in `get_queryset()`.

## Decisions
- D1: Minimal flat-percentage tax calculation on invoice creation — compute `taxable_amount = qty * unit_price` and `tax_amount = (taxable_amount * rate / 100)` quantized to 2dp (`ROUND_HALF_UP`), `round_off = 0`, validating each referenced `TaxRate` is active, effective on `issued_at.date()`, and owned by the issuer or global (`issuer=None`). Keep isolated in `core/apps/billing/services.py` so the future tax-regime engine (#207 out-of-scope) can replace it cleanly.
- D2: PDF download response depends on storage backend — return `302` redirecting to `storage.url(doc.document.name)` for non-local storages (S3/GCS via `django-storages`), and stream via `FileResponse` (attachment) when storage is local `FileSystemStorage`.
- D3: Receipt creation contract and duplicate `payment_ref` — accept optional `invoice` UUID (auto-populates `issuer`, `recipient`, `currency`, and `invoice_ref` when provided), optional client `id` (same `200`/`409` idempotency semantics as invoices), `series`, `template`, `amount_paid`, `payment_ref`, `payment_method?`, `paid_at`, `lines?` (only when `invoice` is null), `locale`, and `notes?`. Duplicate `payment_ref` with a different `id` returns `409`.
- D4: URL mounting and trailing slashes — register `("core.apps.billing.urls", "billing")` in `core_tenant_url_mapping` so endpoints live under `/api/billing/...` matching `users` and `customers`, using `get_api_router_instance()` and `get_nested_api_router_instance()` with standard DRF trailing slashes (`/pdf/`, `/rerender/`).
- D5: Explicit query-parameter filtering in `get_queryset()` — avoids adding a new dependency (`django-filter` is not in `pyproject.toml`).
- D6: Shared financial document issuance & PDF/rerender helpers — invoices and receipts share one base read-only viewset (`BaseDocumentViewSet`) implementing `pdf` and `rerender` actions, avoiding duplicated download/requeue logic.
- D7: Immutable resource protection — invoices and receipts disallow PUT, PATCH, and DELETE (`405`). Templates disallow PUT, PATCH, and DELETE (`405`). Tax rate PATCH rejects any attempt to modify immutable fields (`issuer`, `tax_type`, `rate`, `country`, `valid_from`) with `400`. Parties soft-delete via `DELETE`.
- D8: Deterministic idempotency comparison — canonicalize client request payload (JSON-serializable dict excluding volatile timestamps) before comparing against the stored document's request fingerprint or canonical payload fields so identical retries return `200` with the existing document and conflicting retries return `409`.

## Concerns
| Concern | Plan |
| --- | --- |
| **Tenancy** | All billing models live in `TENANT_APPS`; no tenant column in code. Tenant scoping comes from `django-tenants` schema middleware. Tasks dispatched via `doc.enqueue_render_document()` propagate `_schema_name` on commit. |
| **Data & migrations** | No new models or schema migrations required; all 7 billing models already exist and migrated in #208/#209/#210. No DB backup required for migrations. |
| **Async & retries** | Issuance and `rerender` call `doc.enqueue_render_document()` (via `queue_task(on_commit=True)`). Missing-file `ready` downloads re-queue render and return `202`. Never render PDF synchronously on the request thread. |
| **Failure policy** | Invalid input / schema / immutable tax rate field -> `400`; missing resource -> `404`; conflicting idempotency `id` / duplicate `payment_ref` / failed PDF render / rerender of already-ready doc -> `409`; disallowed HTTP methods -> `405`; anonymous -> `401`; non-staff rerender -> `403`. |
| **Permissions** | All endpoints require `permissions.IsAuthenticated`. `rerender` actions additionally require `permissions.IsAdminUser` (staff only). |
| **Logging & PII** | Never log party tax ID values, emails, phones, or full payloads; log only `doc_type`, `doc_id`, `status`, and `schema_name`. |
| **Compatibility & settings** | No new `app_settings.py` keys or swappable model keys. Resolves all models via `get_<model>_model()` getters at module level. All endpoints exposed in drf-spectacular OpenAPI schema. |

## Tradeoffs & Alternatives Considered
- **Adding `django-filter`:** Rejected to avoid introducing an extra dependency for a small set of exact-match and date-range filters.
- **Signed Django view for local `FileSystemStorage` downloads:** Rejected for now; `FileResponse` matches `FileDownloadAdminMixin` and avoids extra token infrastructure when S3/GCS already supplies signed URLs.
- **Full `india_gst` tax engine inside #211:** Rejected; explicitly out of scope in #207. Flat percentage helper keeps totals accurate for standard rates and stays cleanly replaceable.

## Not doing
- Data migration from the removed `invoices` app.
- Tax regime engine (`india_gst`, CGST/SGST/IGST splitting, place-of-supply rules).
- Draft invoices, voiding, credit notes, quotes, or email delivery (#212/#213).
- Frontend UI templates or admin changes.
