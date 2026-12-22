# Communications

`core.apps.communications` owns tenant email and SMS templates, delivery logs, and application-facing send helpers. It stores message content and delivery history. Provider credentials and provider-specific clients live in [integrations](../integrations/Readme.md); the send workflows live in [services](../../services/Readme.md).

## Tenant models

| Model | Host swappable setting | Role |
| --- | --- | --- |
| `EmailTemplate` | `COMMUNICATIONS_EMAIL_TEMPLATE_MODEL` | Versioned email subject, text body, and optional HTML body. |
| `SMSTemplate` | `COMMUNICATIONS_SMS_TEMPLATE_MODEL` | Versioned SMS text body. |
| `EmailLog` | `COMMUNICATIONS_EMAIL_LOG_MODEL` | Email recipient, status, subject, backend, and optional template reference. |
| `SMSLog` | `COMMUNICATIONS_SMS_LOG_MODEL` | SMS recipient, status, backend, and optional template reference. |

The models are abstract in `models_abstract.py`; `models.py` provides the default concrete implementations. Hosts may substitute each model through the setting in the table and provide its migrations. Both log models retain an optional template link when a delivery references one.

## Template lookup and rendering

`BaseTemplateModel` selects the latest active version for an `interface_type` in the current tenant schema and caches its declared fields. Email templates declare `template` (`txt`), `subject` (`txt`), and `html_template` (`html`). SMS templates declare `template` (`txt`). The concrete model's `render_field()` loads a field through its cached Jinja sandbox. An HTML field is autoescaped; missing variables raise an error.

Named Jinja includes and inheritance use `interface_type::field.extension`, for example `signature::html_template.html`. The loader resolves that reference within the active schema and the same concrete model. `AbstractEmailTemplate.render_email_template()` returns subject, optional HTML, and plain text in that order; `AbstractSMSTemplate.render_sms_template()` returns the text body. Both use `render_field()`, so named includes and inheritance work when sending messages.

## Settings

`app_settings` is the singleton for `CommunicationsSettings`. The host sets its values under `CORE_COMMUNICATIONS_SETTINGS`.

| Setting | Type and default | Use |
| --- | --- | --- |
| `EMAIL_BACKEND` | Import path: `core.services.email.backends.console.CoreConsoleEmailBackend` | Default email backend. |
| `SMS_BACKEND` | Import path: `core.services.sms.backends.console.ConsoleSMSBackend` | Default SMS backend. |
| `EMAIL_INTEGRATION` | Provider key string or `None`; default `None` | Selects an active email provider record in the current tenant schema. |
| `SMS_INTEGRATION` | Provider key string or `None`; default `None` | Selects an active SMS provider record in the current tenant schema. |
| `DEFAULT_FROM_EMAIL` | String: `noreply@example.com` | Sender when an email call supplies none. |

Set `EMAIL_INTEGRATION` to a key such as `sendgrid.email` or `SMS_INTEGRATION` to `twilio.sms`. The helper passes that key to `get_email_service()` or `get_sms_service()`, and `BaseService` stores it on `_integration` and resolves an active matching `Integration` in the current tenant schema. An inactive or missing configured record raises an error. With `None`, no integration record is queried. The helpers also pass the configured backend and sender. Provider credentials and per-tenant mock selection come from the [integrations app](../integrations/Readme.md).

## Public API and delivery logs

`core.apps.communications` exports `app_settings` and the four `get_*_model()` functions. `core.apps.communications.utils` exposes `send_email(to, template_name, rendering_context)` and `send_sms(to, template_name, rendering_context)`. Each resolves and renders a template in the active tenant schema, sends it through the configured service, and returns the full `EmailOutput` or `SMSOutput`. Callers supply only the recipient, template interface type, and rendering context.

The app registers its log models under `communications.emaillog` and `communications.smslog`. Template models are resolved through the four model getters and need no registry. Services queue delivery log writes through the shared service log task after the transaction commits. Logging and delivery are separate operations; see the [service guide](../../services/Readme.md) for the generic log path.

## Fixtures

Production template fixtures live under `fixtures/email_template/` (`otp_send`, `otp_verification`, `account_unlock`) and `fixtures/sms_template/` (`otp`, `otp_send`, `account_unlock`). Formatted `.txt` and `.html` bodies sit in each folder's `templates/` subdirectory and are loaded by `EmailTemplateFixtureSeeder` and `SMSTemplateFixtureSeeder` via `get_template()` / `get_html_template()`. Both seeders run per organization tenant schema via `SeedFixtures` using `GetorCreateObject` so existing host-customized templates are preserved.
