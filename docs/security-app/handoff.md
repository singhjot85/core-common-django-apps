---
slug: security-app
tier: L
status: done
date: 2026-12-25
analysis: docs/security-app/analysis.md
readme: core/apps/security/Readme.md core/apps/integrations/Readme.md
---
# security-app

## Constraints
- "approved, (just keep, fernet as default for local, aes-cbc, aes-gcm as optional opt-ins)"
- App lives at `core/apps/security`, installed in both `DJANGO_TENANT_PUBLIC_APPS` and `DJANGO_TENANT_PRIVATE_APPS`.
- Never commit secrets or plaintext keys; never bypass pre-commit (`--no-verify`).
- Do not push unless explicitly asked.
- Run `make db-dump` before applying any migrations (`make m` / `make ms`).

## Goal
Ship the swappable `core.apps.security` app (envelope encryption with `fernet` default and `aes-256-gcm` / authenticated `aes-256-cbc` opt-ins, ENV KEK provider, schema-isolated `SecurityKey`, advisory-lock `KeyManager`, process-local TTL cache, model-aware encrypted fields + `EncryptedFieldModelMixin`, lazy and eager Celery rotation/revocation) and refactor `core.apps.integrations.CredentialsManager` to use it with `get_credentials()` / `set_credentials()` and PEM file validation.

## Decisions
- D1: New `core/apps/security` app in both public and tenant schemas with swappable `SECURITY_SECURITY_KEY_MODEL`.
- D2: Add `cryptography`; default algorithm `fernet`, opt-ins `aes-256-gcm` and `aes-256-cbc` (Encrypt-then-MAC).
- D3: `BaseKeyProvider` + `EnvironmentKeyProvider` (fail closed on missing/malformed KEKs); no external KMS yet.
- D4: Schema-local `SecurityKey` with conditional unique `is_primary=True`, `CheckConstraint` on `status`/`is_primary`, unique `version`, `PROTECT` FK.
- D5: `EncryptedFieldModelMixin` + model-aware descriptors; atomic `save()` encryption/rotation; no thread-locals.
- D6: `EncryptedJSONField` key-by-key default and `whole_document=True` opt-in; versioned envelopes for char/text/JSON.
- D7: Lazy rotation on save; eager planned revocation via `apps.get_models()` discovery and `queue_task()` Celery batches.
- D8: PostgreSQL advisory locks (shared/exclusive, SHA-256-derived lock ID per `(db_alias, schema)`) + `select_for_update()` row locking in global order.
- D9: Process-local bounded TTL cache (`threading.RLock` + single-flight per key) keyed by `(db_alias, schema, key_id)`.
- D10: `CredentialsManager` inherits `EncryptedFieldModelMixin`, uses `EncryptedJSONField`, adds `get_credentials()` / `set_credentials()`, hides secrets in admin, validates PEM files.
- D11: Phases 1–6 only; defer Phase 7 (KMS, Valkey invalidation, benchmarks) and at-rest file blob encryption.

## Design
- `core/apps/security/Readme.md#data-model-er`
- `core/apps/security/Readme.md#state-machine-fsm`
- `core/apps/security/Readme.md#flows`
- `core/apps/security/Readme.md#public-interface`
- `core/apps/security/Readme.md#settings`
- `core/apps/integrations/Readme.md#data-model-er`
- `core/apps/integrations/Readme.md#public-interface`

## Reuse
- `core/utils/models/base_models.py` (`BaseModel`)
- `core/apps/scheduling/utils.py` (`queue_task()`)
- `core/libraries/admin_settings/utils.py` (`CoreAdminBase`)
- `core/libraries/admin_settings/sites.py` (`private_admin_site`)
- `core/libraries/swappable_settings` (`BaseSettings`, `Settings`)
- `core/apps/integrations/models_abstract.py` (`AbstractCredentialsManager`)
- `core/config/settings/base_models.py` (`DJANGO_TENANT_PUBLIC_APPS`, `DJANGO_TENANT_PRIVATE_APPS`)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `pyproject.toml` | Add `cryptography` dependency |
| A | `core/config/settings/base_models.py` | Register `SECURITY_APP` and `SECURITY_SECURITY_KEY_MODEL` in public and tenant apps |
| A | `sample_project/config/settings/local.py` | Add local `CORE_SECURITY_SETTINGS` wiring (fernet default + dev KEK) |
| A | `sample_project/config/settings/test.py` | Add test `CORE_SECURITY_SETTINGS` wiring |
| A | `core/apps/security/__init__.py` (new) | Export `app_settings` and `get_security_key_model()` |
| A | `core/apps/security/apps.py` (new) | `SecurityConfig` Django app config |
| A | `core/apps/security/app_settings.py` (new) | `SecuritySettings` descriptor class (`CORE_SECURITY_SETTINGS`) |
| A | `core/apps/security/constants.py` (new) | `KeyStatus`, `KeyProviderType`, `EncryptionAlgorithm` choices |
| A | `core/apps/security/exceptions.py` (new) | Typed security exceptions (fail closed) |
| A | `core/apps/security/models_abstract.py` (new) | `AbstractSecurityKey` with constraints and lifecycle helpers |
| A | `core/apps/security/models.py` (new) | Swappable `SecurityKey` subclass |
| A | `core/apps/security/admin.py` (new) | `CoreAdminBase` registration hiding key material |
| A | `core/apps/security/factories.py` (new) | `SecurityKeyFactory` using `get_security_key_model()` |
| B | `core/apps/security/providers/__init__.py` (new) | Provider registry/factory |
| B | `core/apps/security/providers/base.py` (new) | `BaseKeyProvider` ABC (`wrap_key` / `unwrap_key`) |
| B | `core/apps/security/providers/env.py` (new) | `EnvironmentKeyProvider` with versioned KEK lookup |
| B | `core/apps/security/locking.py` (new) | Deterministic advisory lock helpers (shared/exclusive) |
| B | `core/apps/security/cache.py` (new) | Bounded process-local TTL cache with single-flight locking |
| B | `core/apps/security/services/__init__.py` (new) | Service exports |
| B | `core/apps/security/services/encryption.py` (new) | `EncryptionService` (`fernet`, `aes-256-gcm`, `aes-256-cbc` EtM) |
| B | `core/apps/security/services/key_manager.py` (new) | `KeyManager` resolution, provisioning, lifecycle validation, caching |
| B | `core/apps/security/services/rotation.py` (new) | `KeyRotationService`, `apps.get_models()` discovery, planned revocation |
| C | `core/apps/security/fields.py` (new) | `EncryptedFieldMixin`, `EncryptedCharField`, `EncryptedTextField`, `EncryptedJSONField` |
| C | `core/apps/security/mixins.py` (new) | `EncryptedFieldModelMixin` coordinating key FK, save, lazy rotation, deferred fields |
| C | `core/apps/security/tasks.py` (new) | `migrate_key_batch_task` and `finalize_key_revocation_task` |
| D | `core/apps/integrations/models_abstract.py` | Inherit `EncryptedFieldModelMixin`, use `EncryptedJSONField`, add `get_credentials()` / `set_credentials()` |
| D | `core/apps/integrations/validators.py` (new) | PEM credential file parser/size validator |
| D | `core/apps/integrations/admin.py` | Switch to `CoreAdminBase` and exclude plaintext `details` |
| D | `core/apps/integrations/factories.py` | Ensure `CredentialsManagerFactory` works with encryption |
| E | `sample_project/db_migrations/security/0001_initial.py` (new) | Generated via `make mm APP_LABEL=security` |
| E | `sample_project/db_migrations/integrations/0002_*.py` (new) | Generated via `make mm APP_LABEL=integrations` |
| F | `core/tests/security/` (new) | Unit, FSM, concurrency, cache, tenant-isolation, and field tests |
| F | `core/tests/integrations/test_models.py` | Update/extend tests for `get_credentials()` / `set_credentials()` and PEM validation |
| F | `core/tests/security/test_rotation_flow.py` (new) | End-to-end rotation, lazy save, and eager revocation flow tests |

## E2E flows
- Key Provisioning & Rotation: provision primary DEK, rotate to new version, verify old key is `RETIRED` and decrypt-only, cache invalidated post-commit.
- Lazy DEK Rotation on Save: create `CredentialsManager` under DEK v1, rotate to v2, read decrypts via v1 without DB write, save re-encrypts all encrypted fields to v2 atomically (including partial `update_fields`).
- Eager Planned Revocation: mark key `REVOKING`, discover `CredentialsManager` via `apps.get_models()`, run migration batches via `queue_task()`, verify zero live refs, mark `REVOKED`, verify decrypt fails closed.
- Tenant Isolation: public, tenant A, and tenant B maintain independent `SecurityKey` tables, primary keys, advisory locks, and cache entries; tenant A cannot decrypt tenant B's ciphertext.

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A–E, in order | strong |
| tester | Change list section F: unit tests, FSM transition tests, tenant isolation, E2E flows | mid |
| docs | Docstring/type audit of diff, Readme verification (`status: verified`) | cheap |
| reviewer | Read-only review against this file and both Readme designs | strong |

## Risks and compatibility
- `INTEGRATIONS_CREDENTIALS_MANAGER_MODEL` stays intact; existing `CredentialsManager` rows with plaintext `details` require an explicit migration strategy before production rollout.
- Adding `security_key` FK with `PROTECT` blocks deleting referenced `SecurityKey` rows by design.
- `cryptography` must be installed in the Docker image before running `make t` / `make mm`.
- PostgreSQL advisory locks add per-operation DB overhead; keep lock-held sections short and benchmark in Phase 7.

## Definition of done
- [ ] Unit tests in `core/tests/security/` and `core/tests/integrations/` covering all algorithms (`fernet`, `aes-256-gcm`, `aes-256-cbc`), JSON strategies, wrong key, tampered ciphertext, cache, and PEM validation
- [ ] One test per row of the `SecurityKey` FSM transition table, valid and invalid
- [ ] Flow tests in `core/tests/security/test_rotation_flow.py` covering provisioning, rotation, lazy save, eager planned revocation, and tenant isolation
- [ ] Tenant isolation test in `core/tests/security/test_tenant_isolation.py` verifying independent keys, locks, and cache entries across schemas
- [ ] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean)
- [x] Both Readmes verified against the code: `python scripts/check_docs.py core/apps/security/Readme.md --phase done` and `python scripts/check_docs.py core/apps/integrations/Readme.md --phase done` (both pass; `verified-against: f37c1bf 2026-12-25`)
- [ ] `poetry run pre-commit run --all-files` clean
- [ ] `make t` passes
- [ ] Backup taken before migrating: `make db-dump`

## Not doing
- External KMS adapter (`KMSKeyProvider`) — Phase 7.
- Valkey distributed cache / Pub/Sub invalidation — Phase 7.
- Performance benchmarks — Phase 7.
- At-rest file blob encryption in object storage.
- HTTP API endpoints for key management.

## Handoff notes
<!-- implementer -> tester: -->
- Sections A–D implemented on `feature/security-app`: `cryptography`, `SECURITY_APP`/`SECURITY_SECURITY_KEY_MODEL`, `CORE_SECURITY_SETTINGS`, `AbstractSecurityKey`/`SecurityKey`/`SecurityKeyAdmin`/`SecurityKeyFactory`, `EnvironmentKeyProvider`, advisory locks, TTL single-flight cache, `EncryptionService`, `KeyManager`, and `KeyRotationService`.
- Section C added: `core/apps/security/fields.py` (`EncryptedFieldMixin`, `EncryptedCharField`, `EncryptedTextField`, `EncryptedJSONField` key-by-key default + `whole_document=True`, model-aware descriptors, no thread-locals, double-encryption guard, fail closed), `mixins.py` (`EncryptedFieldModelMixin` with `PROTECT` FK, `shared_key_lock` + `select_for_update()` lazy rotation, conflict detection, expanded `update_fields`, bulk write guards), and `tasks.py` (`migrate_key_batch_task`, `finalize_key_revocation_task` with `skip_locked=True` and `schema_context`).
- Section D updated: `AbstractCredentialsManager` inherits `(EncryptedFieldModelMixin, BaseModel)` with `EncryptedJSONField`, `get_credentials()` / `set_credentials()`, PEM validator (`core/apps/integrations/validators.py`), `CoreAdminBase` excluding `details` in `integrations/admin.py`, and `CredentialsManagerFactory` wiring `security_key`.
- Section E NOT run: Docker containers are not running (`docker ps` empty), so `make db-dump`, `make mm APP_LABEL=security`, and `make mm APP_LABEL=integrations` could not be executed.
- Host `poetry run python` has `cryptography 50.0.2`; rebuild/start Docker with updated deps and generate/apply migrations after `make db-dump` before running full Django/DB tests.
<!-- tester -> docs: -->
- Added Section F test suite in `core/tests/security/` (encryption, providers/cache, FSM transitions + constraints, fields/mixin, rotation flows, tenant isolation) and extended `core/tests/integrations/test_models.py` with `get_credentials()`/`set_credentials()`, `__str__` secret-leak guard, and PEM validator tests.
- Verified all 75 non-DB unit tests pass on host via `poetry run pytest --noconftest` (0.26s); `core/tests/conftest.py` has an autouse `provision_test_tenant` fixture that requires Postgres, so `--noconftest` is needed for host-only runs.
- DB-backed tests (`TestSecurityKeyConstraints`, `TestEncryptedFieldsPersistence`, `TestSecurityRotationFlows`, `TestSchemaScopedKeyIsolation`, `TestIntegrationsModels`) could not run because Docker/PostgreSQL is not running and Section E migrations are not yet generated.
- Once Docker is running: run `make db-dump`, generate/apply Section E migrations (`make mm APP_LABEL=security`, `make mm APP_LABEL=integrations`, `make m`, `make ms`), then run `make t TEST_DIR=core/tests/security` and `make t TEST_DIR=core/tests/integrations`.
<!-- docs -> reviewer: -->
- Verified `core/apps/security/Readme.md` and `core/apps/integrations/Readme.md` against `f37c1bf` and set `status: verified` / `verified-against: f37c1bf 2026-12-25`.
- Fixed minor ER diagram field name drift in `core/apps/security/Readme.md` (`created_at` -> `created`, added `modified`) to match `BaseModel` (`TimeStampedModel`) and `SecurityKeyAdmin`.
- Enriched docstrings (`Args:`, `Returns:`, `Raises:`, `Side effects:`) on `AbstractCredentialsManager.get_credentials()`, `set_credentials()`, and `validate_credential_pem_file()`.
- All `core/apps/security/` and `core/apps/integrations/` modules, classes, and functions have docstrings and type annotations (Celery bound-task `self` remains untyped as standard).
- `check_docs.py` passes with exit 0 for both Readmes (`--phase done`) and `analysis.md`/`handoff.md`; no code logic or tests were modified.
<!-- reviewer -> orchestrator: -->
- Reviewer found 0 must-fix and 7 should-fix items; 6 fixed in `dd87712` (`update_fields` dirty clearing, 4-byte length-prefixed CBC MAC framing, `validate=True` base64 decode, `:` guard in `key_id`, `retry-{n}` idempotency suffix, redundant save in `begin_revocation()`, `cryptography >=44.0.0`).
- Left `default_key_cache` import-time init as-is (documented follow-up if runtime `override_settings` on `CACHE_MAX_SIZE` is needed).

## Retro
- Rework rounds: 1 short surgical pass after read-only review (`dd87712`).
- What review caught: base64 strict validation, CBC MAC canonical framing, `update_fields` dirty-attr clearing, retry idempotency key reuse, redundant `target.save()`, and `cryptography` upper bound vs host 50.0.2.
- Docker/PostgreSQL was not running during the session, so Section E migrations (`make db-dump`, `make mm`, `make m`, `make ms`) and DB-backed pytest suites remain pending until Docker is started.
