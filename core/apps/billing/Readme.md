# Billing

The tenant-scoped `billing` app stores saved parties, tax brackets, document numbering, and issued invoice and receipt records. Each document holds one frozen JSON payload and a stored PDF reference. Rendering, payload schemas, email delivery, and APIs belong to later billing sub-issues.

| Model | Purpose | Swappable key |
| --- | --- | --- |
| `Party` | Reusable issuer or recipient profile; address is JSON | `BILLING_PARTY_MODEL` |
| `PartyTaxId` | One tax identity per party and selected scheme | `BILLING_PARTY_TAX_ID_MODEL` |
| `TaxRate` | Effective-dated percentage for an issuer or a global default | `BILLING_TAX_RATE_MODEL` |
| `InvoiceTemplate` | Versioned HTML and CSS for one document type | `BILLING_INVOICE_TEMPLATE_MODEL` |
| `DocumentSeries` | Separate, locked number counter for invoice or receipt | `BILLING_DOCUMENT_SERIES_MODEL` |
| `Invoice` | Issued payload, total, render state, and PDF | `BILLING_INVOICE_MODEL` |
| `Receipt` | Payment evidence, optionally linked to an invoice | `BILLING_RECEIPT_MODEL` |

All seven concrete models extend abstract classes in `models_abstract.py` and ultimately inherit `BaseModel`. `AbstractBillingFinancialDocument` shares fields and issuance rules between Invoice and Receipt. The app is registered only in `TENANT_APPS` and has no tenant column. Host projects may substitute concrete models through the keys above and the getters exported from `core.apps.billing`.

`DocumentSeries.allocate_number()` locks and advances its row. Saving a document with `issued_at` set and no number allocates a number. Call `full_clean()` before saving a document or template: their `clean()` methods check document types and freeze financial or template source content after use. Only `document`, `render_status`, `render_error`, and `sent_at` may then change on an issued document. Django does not call `clean()` on `save()`; the future API must validate before every write. The admin uses `CoreAdminBase` and makes issued documents read-only.

TaxRate stores a Decimal percentage but does not calculate tax. The future tax calculation flow will choose applicable rates and define when and how amounts are rounded. Existing rate brackets keep their percentage and identity; end-date the old row and create a new one. Party tax ID schemes are listed in `constants.py`. Address and payload JSON default to separate empty dictionaries and use Django's JSON encoder with the standard decoder; schema validation will be added with the Pydantic schemas in #209. The sample host routes the initial migration to `sample_project/db_migrations/billing/`.
