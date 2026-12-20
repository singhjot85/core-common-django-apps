# Communications (`core.apps.communications`)

Tenant-scoped email and SMS templates and delivery logs. Template records store
versioned source fields; the shared template base resolves and renders them in a
model-bound Jinja sandbox. Delivery still runs through `core.services`.

| Model | Swappable key |
| :-- | :-- |
| `EmailLog` | `COMMUNICATIONS_EMAIL_LOG_MODEL` |
| `EmailTemplate` | `COMMUNICATIONS_EMAIL_TEMPLATE_MODEL` |
| `SMSLog` | `COMMUNICATIONS_SMS_LOG_MODEL` |
| `SMSTemplate` | `COMMUNICATIONS_SMS_TEMPLATE_MODEL` |

`EmailTemplate` exposes `template` (text), `subject` (text), and
`html_template` (HTML) to the database template loader. `SMSTemplate` exposes
`template` (text). Fields can include or extend another record of the same
model with `interface_type::field.extension`; the loader keeps references in
the current tenant schema.

`core.apps.communications` exports the four `get_*_model()` getters and
`app_settings`. `core.apps.communications.utils` provides the current email and
SMS send and render helpers.
