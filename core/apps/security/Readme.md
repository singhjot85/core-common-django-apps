---
kind: app
status: verified
verified-against: f37c1bf 2026-12-25
---
# Security

## Purpose
`core.apps.security` provides schema-isolated envelope encryption, DEK lifecycle management, key rotation, and model-aware encrypted fields for Django apps in both `public` and tenant schemas. It owns all cryptographic operations so consumers (such as [integrations](../integrations/Readme.md)) only read and write plaintext through normal model APIs. It deliberately does not implement external KMS adapters, Valkey plaintext key caching, or HTTP key-management endpoints.

## Data Model (ER)
| Model | Swappable Key | Schema | Role |
| --- | --- | --- | --- |
| `AbstractSecurityKey` | `SECURITY_SECURITY_KEY_MODEL` | both | Stores wrapped DEK, provider metadata, algorithm, version, primary flag, and lifecycle timestamps. |

```mermaid
erDiagram
    SECURITY_KEY ||--o{ ENCRYPTED_MODEL : "protects (PROTECT FK)"
    SECURITY_KEY {
        uuid id PK
        text encrypted_key
        string provider
        string provider_key_id
        int version UK
        string algorithm
        bool is_primary
        string status
        datetime created
        datetime modified
        datetime retired_at
        datetime revoked_at
    }
```

Constraints enforced per schema:
- Conditional unique constraint on `is_primary=True` (at most one primary DEK per schema).
- Check constraint tying `status='ACTIVE'` ↔ `is_primary=True` (all other statuses require `is_primary=False`).
- Unique constraint on `version` within each schema.
- Foreign keys from `EncryptedFieldModelMixin` models use `on_delete=PROTECT`.

## State Machine (FSM)
```mermaid
stateDiagram-v2
    [*] --> ACTIVE : provision_primary_key()
    ACTIVE --> RETIRED : rotate_primary_key()
    RETIRED --> REVOKING : begin_revocation()
    ACTIVE --> REVOKING : begin_revocation(replace_primary=True)
    REVOKING --> REVOKED : finalize_revocation()
```

| From | Event / Action | To | Guard / Side Effect |
| --- | --- | --- | --- |
| `(none)` | `provision_primary_key()` | `ACTIVE` | Exclusive advisory lock; generates wrapped DEK, sets `is_primary=True` |
| `ACTIVE` | `rotate_primary_key()` | `RETIRED` | Exclusive lock; creates replacement `ACTIVE` primary, sets `is_primary=False`, `retired_at`, invalidates cache post-commit |
| `RETIRED` | `begin_revocation()` | `REVOKING` | Exclusive lock; requires another `ACTIVE` primary to exist |
| `ACTIVE` | `begin_revocation()` | `REVOKING` | Exclusive lock; rotates replacement `ACTIVE` primary first, then marks old key `REVOKING` |
| `REVOKING` | `finalize_revocation()` | `REVOKED` | Exclusive lock; fails if any live `EncryptedFieldModelMixin` rows still reference the key; sets `revoked_at`, invalidates cache post-commit |
| `REVOKED` | any decrypt / encrypt / transition | (rejected) | Fails closed with `KeyRevokedError` / `InvalidKeyTransitionError` |
| `RETIRED` | encrypt | (rejected) | Fails closed with `KeyNotActiveError` (decrypt allowed) |
| `REVOKING` | normal encrypt | (rejected) | Fails closed with `KeyNotActiveError` (controlled migration reads allowed) |

## Flows
### Key Provisioning & Rotation
```mermaid
flowchart LR
    Call["provision / rotate"] --> Lock["pg_advisory_xact_lock (exclusive)"]
    Lock --> Recheck["Recheck active primary"]
    Recheck --> Wrap["Wrap new DEK via KeyProvider"]
    Wrap --> Persist["Retire old & insert new ACTIVE"]
    Persist --> Commit["Commit tx"]
    Commit --> Invalidate["Invalidate process cache"]
```

### Lazy DEK Rotation on Save
```mermaid
flowchart LR
    Save["instance.save()"] --> SharedLock["pg_advisory_xact_lock_shared"]
    SharedLock --> Check{"security_key == primary?"}
    Check -- Yes --> EncryptDirty["Encrypt changed/new fields with instance key"]
    Check -- No --> RowLock["select_for_update() & re-read row"]
    RowLock --> Merge["Decrypt old fields + apply caller changes"]
    Merge --> Reencrypt["Encrypt all encrypted fields with primary DEK"]
    EncryptDirty --> Persist["Atomic DB update"]
    Reencrypt --> Persist
```

### Eager Planned Revocation
```mermaid
flowchart LR
    Start["begin_revocation(key_id)"] --> Transition["Rotate if needed; mark REVOKING & commit"]
    Transition --> Discover["Discover models via apps.get_models()"]
    Discover --> Dispatch["queue_task() batches (after commit)"]
    Dispatch --> Batch["skip_locked() migrate rows to primary"]
    Batch --> Verify["Exclusive lock: assert 0 live refs"]
    Verify --> Finalize["Mark REVOKED & invalidate cache"]
```

## Public Interface
| Surface | Signature / Path | Notes |
| --- | --- | --- |
| Getter | `get_security_key_model()` | Exported from `core.apps.security` |
| Service | `EncryptionService` | Multi-algorithm encrypt/decrypt (`fernet`, `aes-256-gcm`, `aes-256-cbc`) with versioned envelopes |
| Service | `KeyManager` | Resolve, provision, cache (TTL + single-flight), and validate keys under advisory locks |
| Service | `KeyRotationService` | Rotate primary DEK, begin/finalize revocation, discover dependent models |
| Provider | `BaseKeyProvider` / `EnvironmentKeyProvider` | Wrap/unwrap DEKs with versioned KEKs from settings/env |
| Fields | `EncryptedCharField`, `EncryptedTextField`, `EncryptedJSONField` | Model-aware descriptors; JSON supports key-by-key default and `whole_document=True` |
| Mixin | `EncryptedFieldModelMixin` | Adds `security_key` FK (`PROTECT`) and coordinates save/rotation/deferred fields |
| Task | `migrate_key_batch_task` | Idempotent Celery task dispatched via `queue_task()` with schema context |
| Task | `finalize_key_revocation_task` | Verifies zero live references and marks key `REVOKED` |
| Factory | `SecurityKeyFactory` | `core.apps.security.factories` for tests |

## Settings
All keys live in `core/apps/security/app_settings.py` (`CORE_SECURITY_SETTINGS`).

| Key | Descriptor | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `DEFAULT_ALGORITHM` | `Settings` | `str` | `"fernet"` | Default DEK algorithm (`"fernet"`, `"aes-256-gcm"`, or `"aes-256-cbc"`) |
| `KEY_PROVIDER` | `Settings` | `str` | `"ENV"` | Active key provider identifier |
| `ENV_KEKS` | `Settings` | `dict[str, str]` | `{}` | Mapping of versioned `provider_key_id` to base64-encoded KEK material |
| `ACTIVE_KEK_ID` | `Settings` | `str` | `""` | KEK identifier used when wrapping newly provisioned DEKs |
| `CACHE_TTL_SECONDS` | `Settings` | `int` | `300` | Process-local unwrapped DEK cache TTL in seconds |
| `CACHE_MAX_SIZE` | `Settings` | `int` | `128` | Maximum cached DEK entries per process |
| `MIGRATION_BATCH_SIZE` | `Settings` | `int` | `100` | Rows per eager revocation Celery batch |

## Gotchas
- **Algorithm safety:** `fernet` is the local/dev default (AES-128-CBC + HMAC-SHA256). `aes-256-gcm` uses native AEAD with AAD binding `(schema, model, field, json_path?)`. `aes-256-cbc` uses Encrypt-then-MAC (AES-256-CBC + PKCS7 + HMAC-SHA256 over IV, ciphertext, and AAD).
- **Advisory lock scope:** PostgreSQL advisory locks are database-wide, not schema-scoped; lock IDs hash `(db_alias, schema)` via SHA-256 (never Python's randomized `hash()`).
- **Lock order:** Always acquire schema lifecycle lock before row `select_for_update()`. Never acquire an exclusive lifecycle lock while holding a shared lock.
- **Unsupported ORM writes:** `bulk_create`, `bulk_update`, and `QuerySet.update` touching encrypted fields fail explicitly rather than bypassing encryption or rotation.
- **No ambient thread-locals:** Field decryption requires the owning model instance's `security_key` FK context; reading raw values without a key returns ciphertext or fails explicitly according to the field contract.
