---
slug: rules-engine-django
tier: L
status: approved
date: 2027-01-01
approved-by: user
---
# rules-engine-django — Analysis

## Goal
Integrate the pure-Python rule engine (`core.libraries.rules_engine.core`, merged via #92 and #93) into Django as a tenant-scoped, swappable library app under `core/libraries/rules_engine/` for issue #94.

## Context & Reuse
- Core 1 (#92) and Core 2 (#93) are merged on `main` (`9ad4384`) under `core/libraries/rules_engine/core/`.
- `core/libraries/rules_engine/__init__.py` must stay free of Django imports so `import core.libraries.rules_engine.core` requires no Django settings.
- Existing base models inspected: `BaseSemanticVersionModel` (`core/utils/models/base_models/version_base.py`) uses the current `SemanticVersioningModel` (replacing deprecated `SimpleVersionModelMixin`/`BaseVersioningModel`), and `DeletionTrackingModel` (`core/utils/models/soft_delete.py`) provides `is_removed: BooleanField` + `removed_by: ForeignKey`.
- Existing library-app pattern: `core/libraries/swappable_settings/` and `core/libraries/admin_settings/` register in `core/config/settings/base_models.py` and keep concrete migrations in `sample_project/db_migrations/<app>/`.
- Existing admin base: `CoreAdminBase` (`core/utils/admin/base.py`) provides `JSONWidget`, `ReadOnlyMixin`, encrypted-field, and file-download mixins (AGENTS.md rule 16).

## Decisions
- D1: `AbstractRuleEngineRules` inherits from `BaseSemanticVersionModel, DeletionTrackingModel` (non-deprecated semantic versioning + boolean `is_removed` / `removed_by` soft-delete tracking).
- D2: Follow the swappable library-app pattern inside `core/libraries/rules_engine/`: `models_abstract.py` (`AbstractRuleEngineRules`), thin concrete `models.py` (`RuleEngineRules`, `swappable = "RULES_ENGINE_RULE_MODEL"`), registered as a tenant-only app in `core/config/settings/base_models.py` (`PROJECT_APPS` and `DJANGO_TENANT_PRIVATE_APPS`), with `MIGRATION_MODULES["rules_engine"]` in `sample_project/config/settings/{local,test}.py`.
- D3: Keep `core/libraries/rules_engine/__init__.py` free of Django-dependent setup/imports. Provide lazy `get_rule_model()` in `model_access.py`.
- D4: Rule `name` is normalized with `.strip().lower()`. Version resolution: latest returns only `PUBLISHED` + `is_removed=False` ordered by `-version_major, -version_minor, -version_patch`; explicit version returns `PUBLISHED` or `RETIRED` when `is_removed=False`, never drafts or removed records, never falling back to latest.
- D5: `RuleEngineService.execute(name=..., payload=..., version=None)` returns `{"rule_response", "name", "version", "id"}`; `execute_rule(**kwargs)` delegates directly to `execute(**kwargs)["rule_response"]`.
- D6: Process-local thread-safe bounded LRU `CompiledRuleCache` keyed by `(schema_name, rule_id, engine_revision, content_digest)`. Always resolve the eligible DB record from the current tenant schema first; bypass cache for drafts/unsaved dry-runs.
- D7: Enforce immutability of published/retired executable fields (`name`, `version*`, `input_schema`, `output_schema`, `rule`, `context`) on application write paths (model `save()`, custom manager/queryset blocking bulk `update`/`bulk_update`/`bulk_create` bypasses, authoring service, admin/forms).
- D8: Optimistic concurrency via deterministic revision token (SHA-256 digest of `id`, `status`, `modified`, and canonical JSON snapshot) on draft edit, publish, and dry-run; `select_for_update()` + `transaction.atomic()` on lifecycle transitions; unique constraint errors mapped to typed service errors.
- D9: Branch `feature/94-rules-engine-django` from `origin/main` (`9ad4384`). Generate `sample_project/db_migrations/rules_engine/` and run `make db-dump` + `make m`/`make ms` if Docker DB is available.
- D10: Relay runs as Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent.

## Concerns
| Concern | Plan |
| --- | --- |
| **Tenancy** | Tenant-only app (`DJANGO_TENANT_PRIVATE_APPS`). Repository verifies active tenant schema is not `None`/empty/`public` before querying (`RuleTenantContextError`). Cache keys include `schema_name`. Explicit UUID lookups stay schema-scoped. |
| **Data & migrations** | One `RuleEngineRules` row per `(name, version_major, version_minor, version_patch)` per tenant (including retired/removed rows to prevent version reuse). Concrete migrations live in `sample_project/db_migrations/rules_engine/`. Logical backup via `make db-dump` before applying migrations. |
| **Async & retries** | Synchronous execution only. No Celery tasks, network I/O, or Redis compiled AST caching. |
| **Failure policy** | Fail fast with typed exceptions (`RuleNotFoundError`, `RuleVersionNotAvailableError`, `RuleTenantContextError`, `RuleImmutabilityError`, `StaleRevisionError`, `RulePermissionDeniedError`, `RuleLifecycleError`, plus Core `RuleEngineError` subclasses). Publish validation collects all `ValidationIssue` errors before refusing transition. |
| **Permissions** | Custom model permissions (`evaluate_rule`, `debug_rule`, `publish_rule`, `retire_rule`) plus standard Django `view`/`add`/`change`/`delete` codenames. Checked server-side inside `RuleAuthoringService` and `admin.py`. |
| **Logging & PII** | Safe structured logs with `rule_name`, `rule_version`, `rule_id`, `tenant`, `duration_ms`, `cache_hit`, `error_type`, and trace summary counts. Never log raw `input`, `output`, `context`, or full trace by default. |
| **Compatibility** | Pure-Python `core.libraries.rules_engine.core` remains untouched and Django-free. Zero domain-app imports. |
| **Settings** | Descriptor-based `RulesEngineSettings(BaseSettings)` in `app_settings.py` (never instantiated there; singleton in `config.py` / lazy accessor). |

## Tradeoffs & Alternatives Considered
- **`BaseVersioningModel` (deprecated)**: rejected in favor of `BaseSemanticVersionModel + DeletionTrackingModel` because `core/utils/models/versioning.py` explicitly deprecates `SimpleVersionModelMixin` in favor of `version.py`.
- **Redis compiled-plan cache**: out of scope per #94; process-local bounded LRU avoids AST serialization risks and keeps tenant/revision invalidation simple.
- **Public schema fallback**: rejected to preserve strict tenant isolation; missing/public schema raises `RuleTenantContextError`.

## Not doing
- Interactive visual builder/evaluator/debugger UI (#95).
- Persistent execution history/audit table.
- Redis rule resolution cache, caller-side version pinning integration, maker-checker approval, or domain integrations.
