# Integrations

`core.apps.integrations` stores each tenant's provider configuration and credentials. It also houses provider-specific clients. Email and SMS templates, delivery logs, and application-facing send helpers belong to [communications](../communications/Readme.md); reusable delivery workflows belong to [services](../../services/Readme.md).

## Tenant models

| Model | Host swappable setting | Role |
| --- | --- | --- |
| `Integration` | `INTEGRATIONS_INTEGRATION_MODEL` | Selects a service category, active state, mock mode, and optional credentials. |
| `CredentialsManager` | `INTEGRATIONS_CREDENTIALS_MANAGER_MODEL` | Holds provider details, an optional credential file, and optional expiry time. |

An `Integration` points to a `CredentialsManager` through a nullable foreign key. Its `integration_key` identifies a category such as `email`, `sms`, or `payment`; `label` distinguishes configurations, `is_active` records whether the configuration is enabled, and `mock` requests a mock service. Credential files are stored under a path prefixed with the current tenant schema. Treat `details` and files as secrets; keep them out of service logs.

The models are abstract in `models_abstract.py`. Default concrete models and their swappable declarations are in `models.py`. Hosts can substitute models using the settings above and must provide their migrations.

## Provider code and service selection

| Location | Implementation | Service contract |
| --- | --- | --- |
| `providers/email/sendgrid.py` | `SendGridEmailBackend` | Django email backend used by the email service. |
| `providers/sms/twilio.py` | `TwilioSMSBackend` | SMS backend used by the SMS service. |

The service layer looks up the tenant's `Integration` by service key, extracts its credential details, and selects live or mock behavior from `mock`. This lookup currently does not filter on `is_active`. A caller can supply an integration or backend override when needed. Default email and SMS backend classes come from `CORE_COMMUNICATIONS_SETTINGS`; payment defaults come from the optional [payments app](./payments/Readme.md). Provider-specific classes live here, while their interfaces live with the services.

The old `integrations.email` and `integrations.sms` Django apps have been removed. Hosts install `core.apps.communications` for email and SMS models and configure its swappable model keys. The optional payments app remains separate.

## Public surface

| Import | Purpose |
| --- | --- |
| `get_integration_model()` | Resolve the host's configured `Integration` model. |
| `get_credentials_manager_model()` | Resolve the configured credential model. |
| `app_settings` | Access `IntegrationsSettings`; it declares no provider backend defaults. |
| `IntegrationFactory`, `CredentialsManagerFactory` | Create the two root models in development and tests. |
| `core.apps.integrations.utils.send_email` / `send_sms` | Compatibility imports that forward to communications helpers. |

There are no HTTP endpoints or scheduled tasks in this root app. Email and SMS send helpers, templates, and delivery logs are documented in [communications](../communications/Readme.md). Domain log models register with the generic service log task through the [services layer](../../services/Readme.md).
