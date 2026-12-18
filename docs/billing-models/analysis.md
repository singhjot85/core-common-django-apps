# Billing models (#208)

## Contract

The tenant app stores mutable Party and PartyTaxId records, effective-dated TaxRate rows, versioned InvoiceTemplate rows, DocumentSeries counters, and issued Invoice and Receipt documents. Documents hold a frozen JSON payload and stored PDF. The API, PDF rendering, and Pydantic schemas are separate sub-issues; this step defines the database contract and model invariants.

## Design

- **Reuse and placement:** use `BaseModel`, the repository's abstract/concrete swappable model pattern, dynamic getters, and host migration routing. `billing` is a tenant app alongside `invoices` during transition. It has no tenant column or dependency on `invoices`.
- **Database:** seven concrete tables. PartyTaxId is unique per `(party, scheme)`, InvoiceTemplate per `(doc_type, name, version)`, and Invoice/Receipt per `(series, number)`. Receipt payment references are unique. Index document status/date and receipt invoice. Expected volume follows document issuance; indexed fields support lookup and reporting. Series increments use a row lock and transaction.
- **Validation:** model field and date constraints are in this step. Pydantic Address and payload validation belong to #209, so JSON is stored without schema validation until that issue. TaxRate stores percentages; calculation and rounding are deferred until the tax flow defines line/document rounding policy. This deliberately defers the `compute()` method requested by #208.
- **Immutability:** once `issued_at` is set, `AbstractBillingFinancialDocument.clean()` rejects changes to issued content; only PDF render and send fields remain writable. A template's `clean()` rejects HTML/CSS edits after reference. Django does not call `clean()` on `save()`, so the future API/service must call `full_clean()` before document and template writes. Direct queryset updates also bypass model validation.
- **Failures:** invalid mutations raise `ValidationError` and roll back. Number allocation validates series type and performs one atomic, locked update. No retries, async work, logging, cache, cron, or external I/O occur in this models step.
- **Settings and data:** add swappable model keys in project-wide settings. No app-specific settings, fixture, seed data, or reusable library is needed. Future default templates are #209.
- **Tenancy and migration:** `billing` lives in tenant schemas. Generate a fresh host `0001_initial`; migration application changes schemas and requires `make db-dump` first. Do not reset or modify old invoice tables.
- **Docs and tests:** add `billing/Readme.md`, factories, tests for constraints, `clean()` immutability, and independent numbering. Run focused tests and the full suite.

## Open points

- The issue calls the inherited timestamp `created_at`/`modified_at`, but `BaseModel` actually provides `created`/`modified`; use the real base fields.
- The issue lists draft/void status choices while its parent says those flows are out of scope. Define the choices, but implement only issued behavior.
