---
kind: app
status: verified
verified-against: 1a1c41f 2026-12-31
---
# Billing

## Purpose
The tenant-scoped `billing` app stores reusable parties, tax brackets, document numbering series, versioned templates, and issued invoice and receipt snapshots. It validates payloads with Pydantic v2, exposes DRF REST APIs under `/api/billing/`, renders PDF bytes via a tenant-bound Jinja2 sandbox and WeasyPrint, and stores them asynchronously via a tenant-aware Celery task. It is registered only in `TENANT_APPS` and has no tenant column; email tasks and tax-regime engines belong to separate issues.

## Data Model (ER)
All concrete models live in `models.py` and extend abstract classes in `models_abstract.py`. `InvoiceTemplate` inherits `BaseTemplateModel` (semantic versioning, schema-scoped caching, and tenant-bound Jinja2 sandbox via `environment_for_model`). The other six models inherit `BaseModel`.

| Model | Swappable Key | Schema | Role |
| --- | --- | --- | --- |
| `AbstractBillingParty` | `BILLING_PARTY_MODEL` | tenant | Reusable issuer or recipient profile; address is JSON |
| `AbstractBillingPartyTaxId` | `BILLING_PARTY_TAX_ID_MODEL` | tenant | One tax identity per party and selected scheme |
| `AbstractBillingTaxRate` | `BILLING_TAX_RATE_MODEL` | tenant | Effective-dated percentage for an issuer or global default |
| `AbstractBillingInvoiceTemplate` | `BILLING_INVOICE_TEMPLATE_MODEL` | tenant | Semantic-versioned HTML template (`base_template`, `invoice`, `receipt`) with inline CSS |
| `AbstractBillingDocumentSeries` | `BILLING_DOCUMENT_SERIES_MODEL` | tenant | Locked sequential counter for invoice or receipt |
| `AbstractBillingInvoice` | `BILLING_INVOICE_MODEL` | tenant | Issued payload, total, render state, and stored PDF |
| `AbstractBillingReceipt` | `BILLING_RECEIPT_MODEL` | tenant | Payment evidence, optionally linked to an invoice |

```mermaid
erDiagram
    PARTY ||--o{ PARTY_TAX_ID : has
    PARTY ||--o{ TAX_RATE : owns
    PARTY ||--o{ DOCUMENT_SERIES : owns
    PARTY ||--o{ INVOICE : issues_or_receives
    PARTY ||--o{ RECEIPT : issues_or_receives
    DOCUMENT_SERIES ||--o{ INVOICE : numbers
    DOCUMENT_SERIES ||--o{ RECEIPT : numbers
    INVOICE_TEMPLATE ||--o{ INVOICE : renders
    INVOICE_TEMPLATE ||--o{ RECEIPT : renders
    INVOICE ||--o{ RECEIPT : settles
```

## Flows
PDF generation validates a JSON payload against Pydantic v2 schemas, renders the pinned template (inheriting `base_template::template.html` inside the tenant sandbox), and converts HTML + CSS to PDF bytes using WeasyPrint with a strict `url_fetcher` and hard timeout. Async rendering calls `render_document(doc_type, doc_id)` inside the tenant schema via `render_document_pdf`, stores `{schema_name}/billing/{doc_type}s/{year}/{pk}.pdf`, and updates only render fields.

```mermaid
flowchart LR
    API["POST /api/billing/invoices/"] --> Resolve["Resolve parties & compute totals"]
    Resolve --> Validate["Validate InvoicePayload"]
    Validate --> Save["Allocate number & save row"]
    Save --> Enqueue["doc.enqueue_render_document()"]
    Enqueue --> Queue["queue_task (on_commit)"]
    Queue --> Task["render_document_pdf (tenant-aware)"]
    Task --> Core["render_document(doc_type, doc_id)"]
    Core --> Gen["generate_pdf(doc_type, payload, template)"]
    Gen --> Store["Save {schema_name}/billing/{doc_type}s/{year}/{pk}.pdf"]
```

```mermaid
flowchart LR
    Download["GET /api/billing/{docs}/{id}/pdf/"] --> Check{"render_status & file"}
    Check -->|ready + exists| Serve["302 signed URL (external) / FileResponse (local)"]
    Check -->|pending| Wait["202 + Retry-After"]
    Check -->|failed| Fail["409 error code"]
    Check -->|ready + missing| Requeue["enqueue_render_document() -> 202"]
```

## Public Interface

| Surface | Signature / Path | Notes |
| --- | --- | --- |
| Model getters | `get_party_model()`, `get_party_tax_id_model()`, `get_tax_rate_model()`, `get_invoice_template_model()`, `get_document_series_model()`, `get_invoice_model()`, `get_receipt_model()` | Exported from `core.apps.billing` |
| Schemas | `core.apps.billing.schemas` (`PAYLOAD_SCHEMA_REGISTRY`, `InvoicePayload`, `ReceiptPayload`, `PaymentInfo`, `PartyRefInput`, `Address`, `TaxId`, `PartySnapshot`, `Line`, `TaxLine`, `Totals`) | Frozen Pydantic v2 models (`extra="forbid"`, `Decimal` money) registered via `ClassRegistry` |
| Services | `issue_invoice()`, `issue_receipt()`, `receipt_id_for_payment_ref()`, `resolve_party_snapshot()`, `calculate_invoice_lines_and_totals()` | In `core.apps.billing.services`; atomic issuance, deterministic `uuid5` receipt IDs, overpayment rejection, idempotency |
| Utils | `generate_and_deliver_invoice()`, `generate_and_deliver_receipt()` | In `core.apps.billing.utils`; delegates to `get_billing_service()` with default billing hooks |
| Generator | `generate_pdf(doc_type, payload, template) -> bytes` | In `core.apps.billing.rendering.generator`; raises `InvalidPayloadError`, `TemplateRenderError`, or `RenderEngineError` |
| Render tasks | `render_document(doc_type, doc_id, send_email=None)`, `render_document_pdf`, `send_document_email`, `render_pending_documents(batch_size, min_age_seconds)` | In `core.apps.billing.tasks`; tenant-aware async rendering, optional email delivery, and batch helper |
| Enqueue helper | `doc.enqueue_render_document(idempotency_key=None, send_email=None)`, `doc.enqueue_send_email(idempotency_key=None)` | Methods on `AbstractBillingFinancialDocument`; dispatch via `queue_task(on_commit=True)` |
| Filters | `babel`-based `money`, `date`, `number` | Registered on `InvoiceTemplate.additional_jinja_filters()` |
| Admin & CLI | `IssuedDocumentAdmin.requeue_render_action`, `requeue_billing_renders` | Registered on `private_admin_site` via `CoreAdminBase`; async re-queue for `failed` or missing-file documents |

### REST API Endpoints (`/api/billing/`)
All endpoints require authentication (`IsAuthenticated`) and are tenant-scoped by `django-tenants`. No hard deletes (`DELETE` soft-deletes parties).

| Method | Path | Notes |
| --- | --- | --- |
| `GET` / `POST` | `/api/billing/parties/` | List (`?party_type=`, `?search=`) and create parties |
| `GET` / `PATCH` / `DELETE` | `/api/billing/parties/{id}/` | Retrieve, update, or soft-delete a party |
| `GET` / `POST` | `/api/billing/parties/{id}/tax-ids/` | List and add encrypted tax IDs for a party |
| `GET` / `POST` | `/api/billing/tax-rates/` | List (`?country=`, `?issuer=`, `?is_active=`, `?tax_type=`) and create |
| `GET` / `PATCH` | `/api/billing/tax-rates/{id}/` | Retrieve or update only `valid_to`, `is_active` (immutable fields including `name` rejected with `400`) |
| `GET` / `POST` | `/api/billing/templates/` | List (`?doc_type=`, `?name=`, `?is_active=`) and create a new version |
| `GET` | `/api/billing/templates/{id}/` | Retrieve; no PUT/PATCH/DELETE (`405`) |
| `GET` / `POST` | `/api/billing/series/` | List (`?doc_type=`, `?issuer=`) and create numbering series |
| `POST` | `/api/billing/invoices/` | Issue invoice (inline or `party_id` refs; client `id` idempotency: `200` same / `409` conflict); returns `201` |
| `GET` | `/api/billing/invoices/` | List (`?status=`, `?recipient=`, `?issuer=`, `?number=`, `?issued_after=`, `?issued_before=`) |
| `GET` | `/api/billing/invoices/{id}/` | Retrieve (includes `payload`); no PUT/PATCH/DELETE (`405`) |
| `GET` | `/api/billing/invoices/{id}/pdf/` | Download stored PDF (`302` signed URL / `FileResponse`, `202` pending/missing, `409` failed) |
| `POST` | `/api/billing/invoices/{id}/rerender/` | Staff only (`IsAdminUser`); re-queues `failed` or missing-file render (`202`) |
| `POST` | `/api/billing/invoices/{id}/send/` | Queue email delivery for a `ready` invoice PDF (`202`, `409` if not ready) |
| `POST` | `/api/billing/receipts/` | Issue receipt (optional `invoice` auto-fills refs; deterministic `uuid5` from `payment_ref`; matching replay -> `200`, conflict -> `409`, overpayment -> `400`) |
| `GET` | `/api/billing/receipts/` | List (`?invoice=`, `?recipient=`, `?issuer=`, `?payment_ref=`, `?issued_after=`, `?issued_before=`) |
| `GET` | `/api/billing/receipts/{id}/` | Retrieve (includes `payload`); no PUT/PATCH/DELETE (`405`) |
| `GET` | `/api/billing/receipts/{id}/pdf/` | Shared PDF download behavior |
| `POST` | `/api/billing/receipts/{id}/rerender/` | Staff only; shared rerender behavior |
| `POST` | `/api/billing/receipts/{id}/send/` | Queue email delivery for a `ready` receipt PDF (`202`, `409` if not ready) |

## Settings

| Key | Descriptor | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `TEMPLATES_DIR` | `Settings` | `str` | `""` | Optional override dir for default billing templates (defaults to `CORE_APP_DIR/billing/templates_default`) |
| `RENDER_TIMEOUT_SECONDS` | `Settings` | `int` | `15` | Hard time limit in seconds for WeasyPrint PDF rendering |
| `AUTO_SEND_EMAIL_ON_RENDER` | `Settings` | `bool` | `False` | Auto-enqueue `send_document_email` after render succeeds (overridden by runtime `send_email` flag) |
| `EMAIL_TEMPLATE_KEY` | `Settings` | `str` | `""` | Optional `EmailTemplate` interface_type used for billing PDF email delivery |

## Gotchas
- `DocumentSeries.allocate_number()` locks and advances its row in a transaction; saving a document with `issued_at` set and no number allocates one.
- Call `full_clean()` before saving a document or template: `clean()` enforces document-type matching and freezes issued financial fields and used template source (`template`). Only `document`, `render_status`, `render_error`, and `sent_at` remain writable after issuance.
- `InvoiceTemplate.interface_type` accepts `base_template`, `invoice`, or `receipt`; `base_template` holds inline CSS inside `<style>` and layout blocks, and document templates extend `base_template::template.html`.
- `AbstractBillingInvoiceTemplate` inherits `(BaseTemplateModel, SoftDeletableModel)` so `objects` preserves `SemanticVersionManager.latest_qs()`.
- `generate_pdf()` renders the pinned `template` row's source inside `environment_for_model(type(template))`, so historical invoices keep their exact template version while resolving `{% extends %}` inside the current tenant schema.
- WeasyPrint's `url_fetcher` allows only `data:` URIs and configured static/storage assets; external URLs are rejected.
- `TaxRate` stores a `Decimal` percentage; issuance uses a simple flat-percentage helper in `services.py` until a separate tax-regime engine is added.
- `render_document_pdf` overrides `autoretry_for = ()` so permanent errors (`InvalidPayloadError`, `TemplateRenderError`) immediately mark `render_status = failed` without retrying; transient errors (`RenderEngineError`, `OSError`) retry up to 3 times with backoff and mark `failed` on exhaustion.
- Upload paths delegate via `AbstractBillingFinancialDocument.DOCUMENT_UPLOAD_TO` (default: `{schema_name}/billing/{doc_type}s/{year}/{pk}.pdf`) and never use the document number (which may contain `/`).
- Sample host migrations live in `sample_project/db_migrations/billing/`.
- Never re-renders a document that is `ready` with an existing stored file via `/pdf/` or `/rerender/`.
