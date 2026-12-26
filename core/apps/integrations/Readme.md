---
kind: app
status: verified
verified-against: f37c1bf 2026-12-25
---
# Integrations

## Purpose
`core.apps.integrations` stores each tenant's provider configuration and encrypted credentials, and houses provider-specific clients (`SendGridEmailBackend`, `TwilioSMSBackend`). Email and SMS templates, delivery logs, and application-facing send helpers belong to [communications](../communications/Readme.md); reusable delivery workflows belong to [services](../../services/Readme.md). All credential encryption, key selection, and rotation are delegated to [security](../security/Readme.md).

## Data Model (ER)
| Model | Swappable Key | Schema | Role |
| --- | --- | --- | --- |
| `AbstractIntegration` | `INTEGRATIONS_INTEGRATION_MODEL` | tenant | Identifies a provider capability, active state, mock mode, and optional credentials. |
| `AbstractCredentialsManager` | `INTEGRATIONS_CREDENTIALS_MANAGER_MODEL` | tenant | Inherits `EncryptedFieldModelMixin`; stores encrypted provider `details`, optional validated credential `file`, and optional expiry. |

```mermaid
erDiagram
    SECURITY_KEY ||--o{ CREDENTIALS_MANAGER : "protects (PROTECT FK)"
    CREDENTIALS_MANAGER ||--o{ INTEGRATION : credentials
    CREDENTIALS_MANAGER {
        uuid id PK
        uuid security_key_id FK
        string name
        json details "EncryptedJSONField (key-by-key)"
        file file "Validated PEM, private schema path"
        datetime expires_on
    }
    INTEGRATION {
        uuid id PK
        uuid credentials_id FK
        string integration_key
        string label
        bool is_active
        bool has_webhooks
        bool mock
    }
```

An `Integration` references a `CredentialsManager` through a nullable foreign key. Its `integration_key` identifies a provider and capability (for example `twilio.sms` or `sendgrid.email`); the current PostgreSQL schema selects the tenant. `CredentialsManager.details` is stored via `EncryptedJSONField` (key-by-key default) bound to the instance's `security_key`. Uploaded files are validated for allowed cryptographic format (PEM) and size, and stored under `<schema>/credentials/`.

## Public Interface
| Surface | Signature / Path | Notes |
| --- | --- | --- |
| Getter | `get_integration_model()` | Resolve the host's configured `Integration` model |
| Getter | `get_credentials_manager_model()` | Resolve the configured `CredentialsManager` model |
| Method | `Integration.get_credentials()` | Re-read linked `CredentialsManager` from DB, validate `expires_on`, and return freshly decrypted dict |
| Method | `CredentialsManager.get_credentials()` | Return decrypted credential dict from `details` |
| Method | `CredentialsManager.set_credentials(data)` | Persist plaintext credential dict via `save()` (encrypted by `security`) |
| Choices | `IntegrationKeyChoices` / `CredentialsNameChoices` | `LazyDynamicChoices` registries seeded with built-in defaults so hosts can contribute custom entries |
| Setting | `app_settings` | Access `IntegrationsSettings` |
| Factory | `IntegrationFactory`, `CredentialsManagerFactory` | Create integration models in development and tests |
| Facade | `core.apps.integrations.utils.send_email` / `send_sms` | Compatibility imports forwarding to communications helpers |

Provider implementations live under `providers/email/sendgrid.py` (`SendGridEmailBackend`) and `providers/sms/twilio.py` (`TwilioSMSBackend`). There are no HTTP endpoints or scheduled tasks in this root app. The old `integrations.email` and `integrations.sms` Django apps have been removed; the optional [payments app](./payments/Readme.md) remains separate.

## Gotchas
- **Secrets handling:** `CredentialsManagerAdmin` uses `CoreAdminBase` and excludes plaintext `details` from display/list views; `__str__` never includes credential values or decrypted secrets.
- **File validation:** Only valid PEM content within the configured size limit is accepted; extension and MIME type alone are not trusted.
- **File encryption boundary:** At-rest file blob encryption in external object storage is intentionally out of scope for this change; only `details` JSON is envelope-encrypted via `security`.
