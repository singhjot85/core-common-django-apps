---
slug: billing-render-task
tier: M
status: approved
date: 2026-12-30
approved-by: Gurjot Singh
---
# billing-render-task — Analysis

## Goal
Implement #210: add an idempotent, tenant-aware Celery task (`render_document_pdf`) and plain core function (`render_document`) to render and store billing PDFs asynchronously, a cron-ready batch helper (`render_pending_documents`), a model-level `enqueue_render_document()` helper, tenant-scoped PDF upload paths, an async admin action, and a management command to re-queue failed or missing-file documents.

## Decisions
- D1: Add `enqueue_render_document()` as a method on `AbstractBillingFinancialDocument` wrapping `queue_task(..., on_commit=True, idempotency_key=...)` — keeps `save()` free of Celery side effects while giving #211 issue functions and the admin action/command a single call site.
- D2: Update `AbstractBillingFinancialDocument.document` `upload_to` to a callable `billing_document_upload_to(instance, filename)` returning `{schema_name}/billing/{doc_type}s/{year}/{pk}.pdf` — avoids `/` from document numbers, isolates tenants on shared storage, and uses `issued_at.year` (or current UTC year if unset). Requires a migration in `sample_project/db_migrations/billing/`.
- D3: Replace the synchronous `generate_pdf_action` in `IssuedDocumentAdmin` with an async `requeue_render_action` and add a `requeue_billing_renders` management command — eliminates blocking WeasyPrint I/O on the request thread (AGENTS.md rule 3) and supports ops recovery of failed or missing-file documents.
- D4: Override `autoretry_for = ()` on `render_document_pdf` — `TenantAwareTask` defaults to `autoretry_for = (Exception,)`, which would erroneously retry permanent `InvalidPayloadError` and `TemplateRenderError` failures instead of immediately marking `render_status = failed`.
- D5: Split error handling between `render_document()` and `render_document_pdf()` — `render_document()` marks permanent errors (`InvalidPayloadError`, `TemplateRenderError`) as `failed` and returns `False`, while re-raising transient errors (`RenderEngineError`, `OSError`) so the Celery task retries with backoff up to 3 attempts and marks `failed` only on exhaustion.
- D6: Add `render_pending_documents(batch_size=50, min_age_seconds=300)` as a plain function — callable without Celery in tests and ready to wire to Celery Beat later without rewriting core logic.

## Concerns
| Concern | Plan |
| --- | --- |
| **Tenancy** | `billing` is tenant-scoped. `TenantAwareTask` propagates `_schema_name` in message headers and switches schema in `task_prerun`. Upload paths are prefixed with `connection.schema_name`. `idempotency_key` includes `schema_name`, `doc_type`, and `doc_id`. |
| **Data & migrations** | Only `document.upload_to` changes on `AbstractBillingFinancialDocument` (callable path). Generate a migration in `sample_project/db_migrations/billing/`. Run `make db-dump` before `make m` / `make ms`. |
| **Async & retries** | Dispatch via `queue_task("core.apps.billing.tasks.render_document_pdf", doc_type=..., doc_id=..., on_commit=True, idempotency_key=...)` on `settings.CELERY_QUEUE_HEAVY`. `max_retries=3`, `autoretry_for=()`, exponential backoff (`countdown=min(30 * (2 ** retries), 300)`). Re-delivering when `render_status == ready` and the file exists returns early. |
| **Failure policy** | Missing document or non-`issued` invoice: log and return `False`. `InvalidPayloadError` / `TemplateRenderError`: mark `render_status=failed`, store short truncated reason in `render_error`, return `False` without retry. `RenderEngineError` / `OSError`: retry up to 3 times; on exhaustion mark `render_status=failed` with short reason. |
| **Permissions** | Admin action uses existing `IssuedDocumentAdmin` on `private_admin_site`. No new HTTP endpoints. |
| **Logging & PII** | Log `doc_type`, `doc_id`, `schema_name`, outcome, and duration only. Never log `payload` or document contents. |
| **Compatibility & settings** | No new settings keys or swappable model keys. Replaces `IssuedDocumentAdmin.generate_pdf_action` with `requeue_render_action`. Existing `generate_pdf()` signature unchanged. |

## Not doing
- Wiring `render_pending_documents()` into Celery Beat `PeriodicTask` fixtures (deferred until cron schedule is configured).
- Email task implementation or chaining (belongs to the billing email sub-issue #212; `render_document()` returns `bool` so chaining can attach later).
- API endpoints or standalone `issue_invoice` / `issue_receipt` service functions (belong to #211).
