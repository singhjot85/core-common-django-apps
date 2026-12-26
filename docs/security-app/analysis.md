---
slug: security-app
tier: L
status: approved
date: 2026-12-25
approved-by: user
---
# security-app — Analysis

## Goal
Centralize envelope encryption, DEK lifecycle management, key rotation, and model-aware encrypted fields in a new swappable `core.apps.security` app installed in both shared (`public`) and tenant schemas. Refactor `core.apps.integrations.CredentialsManager` to inherit `EncryptedFieldModelMixin`, store `details` in `EncryptedJSONField`, validate uploaded credential files, and expose `get_credentials()` / `set_credentials()`.

## Context & Reuse
- `core/utils/models/base_models.py` (`BaseModel`) provides standard UUID/timestamp base fields for `AbstractSecurityKey`.
- `core/apps/scheduling/utils.py` (`queue_task()`) handles commit-safe, schema-scoped, idempotent Celery dispatch for eager migration and planned revocation batches.
- `core/libraries/admin_settings/utils.py` (`CoreAdminBase`) and `core/libraries/admin_settings/sites.py` (`private_admin_site` / public admin site) apply consistent admin access policies.
- `core/libraries/swappable_settings` (`BaseSettings` + `Settings`) drives `core/apps/security/app_settings.py` without instantiating the class in `app_settings.py`.
- `core/apps/integrations/models_abstract.py` (`AbstractCredentialsManager`) already defines swappable `CredentialsManager` (`INTEGRATIONS_CREDENTIALS_MANAGER_MODEL`) with `details` (`JSONField`) and schema-prefixed `file` (`FileField`).
- `core/config/settings/base_models.py` classifies `DJANGO_TENANT_PUBLIC_APPS` and `DJANGO_TENANT_PRIVATE_APPS` (same pattern as `core.apps.users`).
- `cryptography` is added to `pyproject.toml` dependencies (not currently installed).
- `core/apps/security` lives in `core/apps/` (not `core/libraries/`) because it owns a concrete swappable Django model (`SecurityKey`), schema-local migrations, admin, and Celery tasks.

## Decisions
- D1: App placement & swappable model — `core/apps/security` installed in both `DJANGO_TENANT_PUBLIC_APPS` and `DJANGO_TENANT_PRIVATE_APPS`, exposing swappable `SecurityKey` via `SECURITY_SECURITY_KEY_MODEL` and `get_security_key_model()`.
- D2: Envelope encryption & algorithms — KEKs wrap per-schema DEKs; DEKs encrypt field data. Add `cryptography` dependency. Default algorithm for local/dev is `fernet` (`cryptography.fernet.Fernet`, AES-128-CBC + HMAC-SHA256); `aes-256-gcm` (`AESGCM`) and `aes-256-cbc` (AES-256-CBC + PKCS7 + HMAC-SHA256 Encrypt-then-MAC) are optional opt-ins selected via `SECURITY_DEFAULT_ALGORITHM` and stored per `SecurityKey`.
- D3: Provider abstraction — `BaseKeyProvider` defines `wrap_key` / `unwrap_key` with `provider_key_id`. Ship `EnvironmentKeyProvider` (versioned KEK map from env/settings; fails closed on missing/malformed keys); leave `KMSKeyProvider` out of scope for Phase 7.
- D4: Schema isolation & constraints — No tenant FK on `SecurityKey`; each schema owns its own table. Enforce one primary per schema with a conditional `UniqueConstraint(fields=["is_primary"], condition=Q(is_primary=True))`, `CheckConstraint` binding `status=ACTIVE` ↔ `is_primary=True`, unique `version` per schema, and `on_delete=PROTECT` FK from encrypted models.
- D5: Model-aware field context — `EncryptedFieldModelMixin` adds `security_key` FK (`PROTECT`), exposes model-aware field descriptors that decrypt lazily via `KeyManager` using `instance.security_key`, and coordinates atomic encryption/rotation in `save()`. No ambient thread-local key context.
- D6: JSON encryption strategies — `EncryptedJSONField` defaults to key-by-key encryption (preserving dict keys and JSON scalar types via recursive handling); supports `whole_document=True` opt-in. Versioned string envelopes (`enc:v1:<alg>:<key_id>:...`) for `EncryptedCharField`/`EncryptedTextField` and per-value/doc envelopes for `EncryptedJSONField`.
- D7: Lazy rotation & eager planned revocation — Retired DEKs remain decrypt-only. Next save migrates all encrypted fields on the instance to the current primary DEK atomically (expanding `update_fields` and loading deferred encrypted fields first). Planned revocation transitions `ACTIVE/RETIRED -> REVOKING`, commits, discovers concrete `EncryptedFieldModelMixin` models via `apps.get_models()`, dispatches bounded retryable Celery batches via `queue_task()`, verifies zero live FK references under exclusive lock, then marks `REVOKED`.
- D8: Concurrency & locking — PostgreSQL transaction-level advisory locks (`pg_advisory_xact_lock_shared` for normal encrypt/decrypt, `pg_advisory_xact_lock` for provisioning/rotation/revocation) with a deterministic SHA-256-derived 64-bit lock ID scoped to `(db_alias, schema)`. Row migration uses `select_for_update()`. Global lock order: schema lifecycle lock → row lock (stable ID order) → update. Re-read persisted row on migration and preserve caller-modified dirty fields; raise on conflicting concurrent updates.
- D9: Process-local key cache — Bounded TTL cache for unwrapped DEKs keyed by `(db_alias, schema, key_id)`, protected by `threading.RLock` + per-key single-flight lock. No Valkey plaintext DEK caching. Invalidate after committed lifecycle transitions.
- D10: `CredentialsManager` integration — `AbstractCredentialsManager` inherits `EncryptedFieldModelMixin`, uses `EncryptedJSONField` for `details`, exposes `get_credentials()` / `set_credentials()`, restricts admin/repr from leaking plaintext, and validates uploaded credential files (PEM format + size limit + private schema-prefixed storage).
- D11: Scope boundary — Implement Phases 1–6 (core `security` app, algorithms, ENV provider, caching, fields/mixin, lazy/eager rotation, `CredentialsManager` refactor + file validation). Defer Phase 7 (external KMS adapter, Valkey invalidation, benchmarking) and at-rest encrypted file blob storage.

## Concerns
| Concern | Plan |
| --- | --- |
| **Tenancy** | `core.apps.security` is in both `DJANGO_TENANT_PUBLIC_APPS` and `DJANGO_TENANT_PRIVATE_APPS`. Every `SecurityKey` and encrypted row lives in its schema; advisory lock keys include `(db_alias, schema)`. Celery tasks pass `schema_name` and execute inside tenant context via `queue_task()` / `TenantAwareTask`. |
| **Data & migrations** | Add `SecurityKey` table in `public` and every tenant schema; add nullable `security_key` FK to `CredentialsManager` (and migrate `details` format). Run `make db-dump` before `make m` / `make ms`. Use `sample_project/db_migrations/` for concrete host migrations. |
| **Async & retries** | Eager revocation batches dispatch via `queue_task()` with deterministic `idempotency_key` (`security:revoke:<schema>:<key_id>:<model>:<batch>`), `dispatch_after_commit=True`, bounded batch size, `select_for_update(skip_locked=True)`, and retry/revisit pass before finalization. |
| **Failure policy** | Fail closed on missing/malformed KEK, wrong key, tampered ciphertext, unsupported algorithm, or `REVOKED` key access; raise typed errors from `core/apps/security/exceptions.py` (subclassing project base exceptions where appropriate). Never swallow crypto or lock errors or silently fall back to plaintext. |
| **Permissions** | `SecurityKeyAdmin` uses `CoreAdminBase` and never exposes wrapped/unwrapped key material. `CredentialsManagerAdmin` hides plaintext `details`. No unauthenticated HTTP endpoints are added. |
| **Logging & PII** | Never log KEKs, DEKs, nonces, tokens, or decrypted `details`. Log only key UUID, version, status, algorithm, schema name, model label, and batch counts. |
| **Compatibility & settings** | Keep `INTEGRATIONS_CREDENTIALS_MANAGER_MODEL` swappable key intact. Add `SECURITY_SECURITY_KEY_MODEL` and `SecuritySettings` in `core/apps/security/app_settings.py` (`CORE_SECURITY_SETTINGS`). `EncryptedCharField`/`EncryptedTextField`/`EncryptedJSONField` raise explicitly on unsupported bulk writes (`bulk_create`/`bulk_update`/`QuerySet.update`) when values need encryption/rotation. |

## Tradeoffs & Alternatives Considered
- **Fernet-only vs multi-algorithm (`fernet` default + `aes-256-gcm` / `aes-256-cbc` opt-in):** User explicitly requested `fernet` as default for local and `aes-cbc` / `aes-gcm` as optional opt-ins. Multi-algorithm dispatch via `EncryptionService` keyed by `key.algorithm` keeps decrypt unambiguous. Note: `aes-256-cbc` uses Encrypt-then-MAC (HMAC-SHA256) so it remains authenticated.
- **Thread-local key context vs model-aware descriptors:** Rejected thread-local context because it leaks across nested operations and async/Celery execution.
- **Persistent encrypted-model registry vs `apps.get_models()`:** `apps.get_models()` avoids drift and extra tables; cached in memory after app init.
- **Valkey plaintext DEK cache vs process-local TTL cache:** Plaintext DEKs stay process-local only; Valkey invalidation is deferred to Phase 7.
- **Unauthenticated CBC vs Encrypt-then-MAC CBC:** Unauthenticated AES-CBC is vulnerable to padding-oracle/bit-flip attacks; Encrypt-then-MAC with HMAC-SHA256 satisfies the AES-CBC requirement safely.

## Not doing
- External KMS provider implementation (`AWS KMS`, `Azure Key Vault`, etc.) — Phase 7.
- Valkey distributed cache or Pub/Sub invalidation — Phase 7.
- Performance benchmarking suite — Phase 7.
- Encrypting uploaded credential file blobs at rest in external object storage (format/size validation + private path only in this task).
- Automatic deletion of `SecurityKey` rows or emergency compromise override UI.
- Exposing REST API endpoints for key management (admin/service/task surface only).
