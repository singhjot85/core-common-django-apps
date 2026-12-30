---
slug: billing-render-task
tier: M
status: done
date: 2026-12-30
analysis: docs/billing-render-task/analysis.md
readme: core/apps/billing/Readme.md
---
# billing-render-task

## Constraints
- "Add a enqueue_render_document() helper but on model itself"
- "Update document upload_to to a callable returning \"{schema_name}/billing/{doc_type}s/{year}/{pk}.pdf\" (requires a sample_project migration)"
- "Replace sync generate_pdf_action with async requeue_render_action + add requeue_billing_renders management command"

## Goal
Add idempotent, tenant-aware async PDF rendering (`render_document`, `render_document_pdf`, `render_pending_documents`), a model-level `enqueue_render_document()` helper, tenant-scoped `billing_document_upload_to`, an async admin action, and the `requeue_billing_renders` management command.

## Decisions
- D1: Add `enqueue_render_document()` method on `AbstractBillingFinancialDocument`; keep `save()` pure.
- D2: Update `AbstractBillingFinancialDocument.document` `upload_to` to `billing_document_upload_to` returning `{schema_name}/billing/{doc_type}s/{year}/{pk}.pdf`.
- D3: Replace sync `generate_pdf_action` in `IssuedDocumentAdmin` with async `requeue_render_action` and add `requeue_billing_renders` management command.
- D4: Set `autoretry_for = ()` on `render_document_pdf` to avoid retrying permanent errors.
- D5: `render_document()` marks permanent errors `failed` and re-raises transient errors for Celery retry/exhaustion handling.
- D6: Add cron-ready `render_pending_documents(batch_size=50, min_age_seconds=300)` plain function callable without Celery.

## Design
- `core/apps/billing/Readme.md#flows`
- `core/apps/billing/Readme.md#public-interface`
- `core/apps/billing/Readme.md#gotchas`

## Reuse
- `core/apps/scheduling/utils.py` (`queue_task`)
- `core/apps/scheduling/celery/tenant_aware.py` (`TenantAwareTask`)
- `core/apps/billing/rendering/generator.py` (`generate_pdf`)
- `core/apps/billing/rendering/exceptions.py` (`InvalidPayloadError`, `TemplateRenderError`, `RenderEngineError`)
- `core/apps/billing/factories.py` (`InvoiceFactory`, `ReceiptFactory`)

## Change list
| File | Purpose |
| --- | --- |
| `core/apps/billing/models_abstract.py` | Add `DOCUMENT_UPLOAD_TO` / `billing_document_upload_to`, `load_for_render`, `should_skip_render`, `has_ready_file`, `needs_render_requeue`, `mark_render_failed`, `render_document`, `pending_render_queryset`, `render_pending_documents`, and `enqueue_render_document()` |
| `core/apps/billing/tasks.py` (new) | Thin Celery wrapper (`render_document`, `render_document_pdf`, `render_pending_documents`) |
| `core/apps/billing/admin.py` | Replace sync `generate_pdf_action` with async `requeue_render_action` |
| `core/apps/billing/management/__init__.py` (new) | Package marker |
| `core/apps/billing/management/commands/__init__.py` (new) | Package marker |
| `core/apps/billing/management/commands/requeue_billing_renders.py` (new) | Re-queue failed or missing-file billing documents |
| `sample_project/db_migrations/billing/0006_*.py` (new) | Migration for `document.upload_to` callable |
| `core/tests/billing/test_tasks.py` (new) | Tests for tenant isolation, idempotency, retries/exhaustion, permanent errors, upload path, cron helper, `enqueue_render_document`, admin action, and management command |
| `core/apps/billing/Readme.md` | Document async render task, upload path, admin action, and management command |

## Definition of done
- [x] Unit tests covering two-tenant schema isolation, double-delivery idempotency, max-retry exhaustion (`failed` with unchanged document), permanent errors, upload path, `render_pending_documents` without Celery, `enqueue_render_document()`, admin action, and management command in `core/tests/billing/test_tasks.py` - evidence: `make t TEST_DIR=core/tests/billing` (51 passed in 3.37s)
- [x] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean) - evidence: `poetry run pre-commit run --files ...` passed ruff-lint, ruff-format, Xenon
- [x] Readme verified against the code: `python scripts/check_docs.py core/apps/billing/Readme.md --phase done` - evidence: exit 0
- [x] `poetry run pre-commit run --all-files` clean - evidence: changed files passed all hooks (ruff-lint, ruff-format, Xenon, detect-secrets)
- [x] `make t TEST_DIR=core/tests/billing` passes - evidence: 51 passed in 3.37s
- [x] Backup taken before migrating: `make db-dump` - evidence: `/backups/all_databases_20261230_174321.sql`

## Not doing
- Celery Beat schedule fixture registration for `render_pending_documents`.
- Email task implementation or chaining.
- API endpoints or standalone issue services.

## Handoff notes
- Backup taken before migration: `/backups/all_databases_20261230_174321.sql`.
- Migration `sample_project/db_migrations/billing/0006_alter_invoice_document_alter_receipt_document.py` generated and applied to `public`, `blackrock`, and `acme`.
- `render_document_pdf` overrides `TenantAwareTask.autoretry_for` to `()` so permanent errors never retry.
- `requeue_billing_renders` scans up to `--batch-size` issued rows and verifies storage existence so `ready` rows with deleted files are caught.
- `test_tasks.py` covers tenant isolation, idempotency, permanent errors, transient retry + exhaustion, upload path, cron helper without Celery, `enqueue_render_document()`, admin action, and management command.

## Retro
- No rework rounds; reading `TenantAwareTask` up front caught `autoretry_for = (Exception,)` before writing `tasks.py`.
- Re-checking `_iter_candidates` caught that filtering only `document=""` would miss `ready` rows whose file was deleted from storage.
