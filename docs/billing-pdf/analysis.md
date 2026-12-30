---
slug: billing-pdf
tier: L
status: approved
date: 2026-12-28
approved-by: singhjot85
---
# billing-pdf — Analysis

## Goal
Add Pydantic v2 payload schemas, WeasyPrint PDF generation, locale-aware formatting (`babel`), static-asset/font loading with a strict `url_fetcher`, and inheritable seed templates (`base_template`, `invoice`, `receipt`) to `core.apps.billing` (#209). Convert `AbstractBillingInvoiceTemplate` to inherit `BaseTemplateModel` so it reuses the project's cached, tenant-bound Jinja2 sandbox.

## Context & Reuse
- `core.utils.models.BaseTemplateModel` (`core/utils/models/base_models/template_base.py`): provides semantic versioning (`version_major`, `version_minor`, `version_patch`, `version`), schema-scoped caching (`ModelFieldCachingMixin`), and tenant-bound Jinja2 sandbox via `environment_for_model(cls)`.
- `core.utils.jinja2.environment.environment_for_model`: `ImmutableSandboxedEnvironment` with `ModelTemplateLoader`, `autoescape` for `.html`, `StrictUndefined`, `CORE_SANDBOX_FILTERS`, `CORE_URL_SANDBOX` (`static`), and schema-locked `join_path()` for `{% extends %}` / `{% include %}`.
- `core.apps.communications.models_abstract.AbstractEmailTemplate`: reference pattern for subclassing `BaseTemplateModel` with `TEMPLATE_FIELDS` and `CACHABLE_FIELDS`.
- `local_data/ux_mockups/templates/invoice.html`: visual design source for `base_template` CSS and `invoice` template layout.
- `pymupdf` (already listed in `pyproject.toml` optional `ocr` extra): reused instead of adding `pdfplumber` if PDF text extraction is needed in tests.
- `core.apps.billing`: tenant-scoped app with 7 swappable models, factories, admin, and migrations in `sample_project/db_migrations/billing/`.

## Decisions
- D1: Convert `AbstractBillingInvoiceTemplate` to inherit `BaseTemplateModel` (keeping `SoftDeletableModel` if soft delete is preserved) with `INTERFACE_TYPE_CHOICES` (`base_template`, `invoice`, `receipt`) and `TEMPLATE_FIELDS = {"template": "html", "css": "css"}`. Reuses `environment_for_model(cls)` for tenant-isolated inheritance (`{% extends "base_template::template.html" %}`).
- D2: Preserve historical template pinning when rendering an issued document: `generate_pdf()` renders the supplied `template` row's source through `environment_for_model(type(template))` rather than always fetching the latest active version via `render_field()`.
- D3: Translate the mockup `local_data/ux_mockups/templates/invoice.html` into self-contained CSS in `base_template`'s `css` field (no Tailwind CDN, no Google Fonts CDN), with `@page` margins, repeating `thead`, and `break-inside: avoid` on table rows.
- D4: Static assets (SVG logos, lightweight Noto Sans Latin/Devanagari font files) are referenced via Jinja's `static()` global and resolved by a custom WeasyPrint `url_fetcher` that allows only `data:` URIs and configured static/storage assets, blocking all other external URLs.
- D5: Do not install CJK/Arabic apt font packages in the Dockerfile yet; test first with lightweight Noto Sans in static assets and only add apt font packages if rendered PDFs fail visual requirements.
- D6: Add `pydantic`, `weasyprint`, and `babel` to `pyproject.toml` dependencies. Do not add `pdfplumber`; reuse `pymupdf` where PDF text inspection is needed in tests.
- D7: Keep #208 deferrals (`TaxRate.compute()` and `clean()`-based immutability on `InvoiceTemplate` and `AbstractBillingFinancialDocument`) unchanged.
- D8: Define three explicit rendering exceptions (`InvalidPayloadError`, `TemplateRenderError`, `RenderEngineError`) so the future Celery render task can distinguish permanent failures from retryable engine errors.
- D9: Enforce a hard render time limit around WeasyPrint HTML-to-PDF conversion so slow or pathological templates cannot hang a worker.

## Concerns
| Concern | Plan |
| --- | --- |
| **Tenancy** | `InvoiceTemplate` inherits `BaseTemplateModel` so cache keys and `ModelTemplateLoader` `join_path()` stay scoped to `connection.schema_name`. Cross-tenant `{% extends %}` is rejected with `TemplateNotFound`. |
| **Data & migrations** | Changing `AbstractBillingInvoiceTemplate` to inherit `BaseTemplateModel` replaces `doc_type`/`html`/`version` with `interface_type`/`template`/semantic version fields and adds a billing migration in `sample_project/db_migrations/billing/`. Run `make db-dump` before applying. Seed default `base_template`, `invoice`, and `receipt` templates via a seeder (`core/apps/billing/fixtures/` or `core/setup/billing/`). |
| **Failure policy** | Invalid Pydantic payloads raise `InvalidPayloadError` (permanent). Jinja syntax/undefined/sandbox errors raise `TemplateRenderError` (permanent). WeasyPrint timeouts or engine crashes raise `RenderEngineError` (retryable). No silent fallbacks. |
| **Logging & PII** | Never log full invoice payloads or party PII; log only document type, template identifier/version, and error type/message. |
| **Compatibility & settings** | `InvoiceTemplate` field renames affect `core/apps/billing/admin.py`, `factories.py`, `models_abstract.py`, and `core/tests/billing/test_models.py`. Update all callers and `billing/Readme.md` together. |

## Tradeoffs & Alternatives Considered
- **Separate `DictLoader` sandbox (`billing/rendering/sandbox.py`) vs. `BaseTemplateModel`:** Rejected a separate `DictLoader` because `BaseTemplateModel` already provides a tenant-bound `ImmutableSandboxedEnvironment` with inheritance, caching, and versioning.
- **Tailwind CDN / Google Fonts CDN:** Rejected because PDF rendering must not perform arbitrary external network I/O and WeasyPrint's `url_fetcher` blocks external URLs.
- **Installing CJK/Arabic apt fonts upfront:** Deferred per user preference; keep image minimal and test with static Noto Sans first.
- **Adding `pdfplumber`:** Rejected in favor of reusing `pymupdf` already declared in `pyproject.toml`'s `ocr` extra.

## Not doing
- Visual/screenshot browser UI testing for PDF layout.
- Celery render task, storage upload, or email delivery (#210–#213).
- `TaxRate.compute()` tax calculation engine or `india_gst` regime.
- Changing `AbstractBillingPartyTaxId` (left to the user's existing local edit).
