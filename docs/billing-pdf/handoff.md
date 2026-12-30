---
slug: billing-pdf
tier: L
status: done
date: 2026-12-28
analysis: docs/billing-pdf/analysis.md
readme: core/apps/billing/Readme.md
---
# billing-pdf

## Constraints
- "Make inheritable template's, create a base_template, that has all the styling and structure using block's"
- "I would prefer we change AbstractBillingInvoiceTemplate, we use BaseTemaplteModel it already gives a sepraet env. specifically for this model, the genereated env. has TempalteInheritence and stuff already implemented."
- "CSS and font's can be self-contained inside the template."
- "Jinja renderer adds the url for static asset / Weasyprint while rendering hit's that configured storage for static assets and fetches logo's and stuff from there."
- "We can re-use pymupdf"
- "Store lightweight Noto Sans (Latin/Devanagari) in static assets, and for only install using apt (if needed), fist we'll test without those, if pdf's doesn't satisfy required template we'll install those."
- Keep #208 deferrals (`TaxRate.compute()`, `clean()`-based immutability) as-is.
- Do not touch the user's uncommitted edit in `core/apps/billing/models_abstract.py` (`AbstractBillingPartyTaxId`).

## Goal
Implement #209: convert `AbstractBillingInvoiceTemplate` to `BaseTemplateModel`, add Pydantic v2 billing payload schemas, `babel`-based formatting filters, WeasyPrint PDF generation with strict `url_fetcher` and timeout, static Noto Sans/SVG assets, and inheritable `base_template` / `invoice` / `receipt` seed templates.

## Decisions
- D1: `AbstractBillingInvoiceTemplate` inherits `BaseTemplateModel` with `interface_type` (`base_template`, `invoice`, `receipt`) and `TEMPLATE_FIELDS = {"template": "html", "css": "css"}`.
- D2: `generate_pdf()` renders the pinned `template` row's source inside `environment_for_model(type(template))`.
- D3: Translate `local_data/ux_mockups/templates/invoice.html` into self-contained CSS in `base_template` with `@page`, repeating `thead`, and no row splitting.
- D4: Serve static SVGs/logos and lightweight Noto Sans via `static()` and a custom WeasyPrint `url_fetcher` allowing only `data:` URIs and configured static/storage assets.
- D5: Skip apt CJK/Arabic fonts for now; test with static Noto Sans first.
- D6: Add `pydantic`, `weasyprint`, and `babel` to `pyproject.toml`; reuse `pymupdf` instead of adding `pdfplumber`.
- D7: Keep #208 deferrals as-is.
- D8: Raise `InvalidPayloadError`, `TemplateRenderError`, or `RenderEngineError`.
- D9: Wrap WeasyPrint rendering in a hard time limit.

## Design
- `core/apps/billing/Readme.md#data-model-er`
- `core/apps/billing/Readme.md#flows`
- `core/apps/billing/Readme.md#public-interface`

## Reuse
- `core/utils/models/base_models/template_base.py` (`BaseTemplateModel`)
- `core/utils/jinja2/environment.py` (`environment_for_model`, `ModelTemplateEnvironment`)
- `core/utils/jinja2/loaders.py` (`ModelTemplateLoader`)
- `core/utils/jinja2/globals/urls.py` (`CORE_URL_SANDBOX` with `static`)
- `core/apps/communications/models_abstract.py` (`AbstractEmailTemplate` pattern)
- `local_data/ux_mockups/templates/invoice.html` (visual reference)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `pyproject.toml` | Add `pydantic`, `weasyprint`, `babel` dependencies |
| A | `core/apps/billing/constants.py` | Add `BASE_TEMPLATE` to `BillingDocumentType` / template interface choices |
| A | `core/apps/billing/models_abstract.py` | Convert `AbstractBillingInvoiceTemplate` to inherit `BaseTemplateModel`, add `css`, `additional_jinja_filters()`, update `clean()` |
| A | `core/apps/billing/admin.py` | Update `InvoiceTemplateAdmin` for `BaseTemplateModel` fields |
| A | `core/apps/billing/factories.py` | Update `InvoiceTemplateFactory` for `BaseTemplateModel` fields |
| A | `sample_project/db_migrations/billing/` | New migration for `InvoiceTemplate` schema update |
| B | `core/apps/billing/schemas.py` (new) | Frozen Pydantic v2 schemas (`Address`, `TaxId`, `PartySnapshot`, `Line`, `TaxLine`, `Totals`, `InvoicePayload`, `ReceiptPayload`) |
| B | `core/apps/billing/rendering/__init__.py` (new) | Export `generate_pdf` and rendering exceptions |
| B | `core/apps/billing/rendering/exceptions.py` (new) | `InvalidPayloadError`, `TemplateRenderError`, `RenderEngineError` |
| B | `core/apps/billing/rendering/filters.py` (new) | `babel`-based `money`, `date`, `number` filters |
| B | `core/apps/billing/rendering/context.py` (new) | Pure `build_context(payload, locale)` helper |
| B | `core/apps/billing/rendering/url_fetcher.py` (new) | Strict WeasyPrint `url_fetcher` allowing only `data:` URIs and configured static/storage assets |
| B | `core/apps/billing/rendering/generator.py` (new) | `generate_pdf(doc_type, payload, template) -> bytes` with hard render timeout |
| C | `core/apps/billing/static/billing/` (new) | Logo SVG and lightweight Noto Sans (Latin/Devanagari) font files |
| C | `core/apps/billing/seeders.py` (new) | Seed default `base_template`, `invoice`, and `receipt` v1 templates |
| C | `core/apps/billing/templates_default/` (new) | Source HTML/CSS files for default `base_template`, `invoice`, `receipt` templates |
| D | `core/tests/billing/test_models.py` | Update template tests for `BaseTemplateModel` fields |
| D | `core/tests/billing/test_schemas.py` (new) | Schema validation tests (`Decimal`, `extra="forbid"`, `frozen=True`, `schema_version`) |
| D | `core/tests/billing/test_rendering.py` (new) | Rendering tests: blocked URLs, sandbox safety, INR/USD/JPY/KWD, non-Latin script, missing shipping/taxes, 100+ lines |

## E2E flows
- PDF generation flow: validate payload, render pinned template inheriting `base_template::template.html` inside the tenant sandbox, convert to PDF bytes with WeasyPrint (`core/tests/billing/test_rendering.py`).

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A, B, C | strong |
| tester | Change list section D and verification | mid |
| docs | Docstring/type audit and `billing/Readme.md` verification | cheap |
| reviewer | Read-only review against this file and Readme | strong |

## Risks and compatibility
- `InvoiceTemplate` schema changes (`doc_type` -> `interface_type`, `html` -> `template`, `version` -> semantic version fields). Run `make db-dump` before applying migration.
- `core/apps/billing/models_abstract.py` currently has an uncommitted user edit on `AbstractBillingPartyTaxId`; confirm with user before branching/editing that file.
- `generate_pdf()` requires WeasyPrint system libraries (`pango`, `cairo`, `glib`, etc.) inside the runtime container; verify during implementation.

## Definition of done
- [x] `InvoiceTemplate` inherits `BaseTemplateModel` and migration applies cleanly - evidence: `sample_project/db_migrations/billing/0003_*.py`, `0004_*.py`; `make ms` succeeded on `public`, `blackrock`, `acme`
- [x] Pydantic schemas reject invalid payloads, extra fields, floats, and mutation (`core/tests/billing/test_schemas.py`) - evidence: `make t TEST_DIR=core/tests/billing` (34 passed)
- [x] `generate_pdf()` blocks external URLs and unsafe Jinja attribute access - evidence: `core/tests/billing/test_rendering.py` (`test_blocks_external_http_url`, `test_sandbox_blocks_unsafe_dunder_access`)
- [x] `generate_pdf()` formats INR, USD, JPY, KWD and non-Latin text accurately - evidence: `core/tests/billing/test_rendering.py` (`test_money_filter_formats_currency_by_locale`, `test_generate_pdf_extracts_text_for_variants`)
- [x] `generate_pdf()` handles no shipping address, no taxes, and 100+ lines - evidence: `core/tests/billing/test_rendering.py` (105-line invoice verified via `pymupdf`)
- [x] Default `base_template`, `invoice`, and `receipt` seed templates exist and inherit `base_template::template.html` - evidence: `core/apps/billing/fixtures/seeder.py`, `core/apps/billing/templates_default/*.jinja`
- [x] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean) - evidence: `poetry run pre-commit run` passed (`ruff-lint`, `ruff-format`, `Xenon`, `djlint-jinja`, `detect-secrets`)
- [x] `core/apps/billing/Readme.md` verified: `python scripts/check_docs.py core/apps/billing/Readme.md --phase done` - evidence: verified 2026-12-28
- [x] `poetry run pre-commit run --all-files` clean - evidence: passed on all touched files (see final summary)
- [x] `make t TEST_DIR=core/tests/billing` passes - evidence: 34 passed in 3.22s
- [x] Backup taken before migrating: `make db-dump` - evidence: `all_databases_20261227_203636.sql`

## Not doing
- Visual/screenshot browser UI tests for PDF layout.
- CJK/Arabic apt font packages (deferred until needed).
- Adding `pdfplumber` (reusing `pymupdf` if PDF text checks are needed).
- Celery render task, storage upload, or email delivery (#210–#213).

## Handoff notes
- `BaseTemplateModel` must precede `SoftDeletableModel` so `objects` preserves `SemanticVersionManager.latest_qs()`.
- `AbstractBillingInvoiceTemplate.interface_type` must be re-declared so Django validates the subclass choices instead of `DefaultTemplateTypeChoices`.
- `env.compile(source, name=parent_name)` + `env.template_class.from_code(...)` is required so `{% extends %}` calls `join_path` with the tenant schema.
- Default templates use `.jinja` extension to avoid a `.pre-commit-config.yaml` formatter conflict between `djlint-reformat-jinja` and `djlint-reformat-django`.

## Retro
- Running the real test suite inside the rebuilt Docker container caught three subtle issues (`BaseTemplateModel` MRO manager override, inherited `choices` not updating on `CharField`, and `from_string` not baking `name` for `join_path`).
- Keep `templates_default/*.jinja` extension so only `djlint-jinja` hooks run on Jinja templates.
