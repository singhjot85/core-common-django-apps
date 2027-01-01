---
slug: rules-engine-django
tier: L
status: done
date: 2027-01-01
analysis: docs/rules-engine-django/analysis.md
readme: core/libraries/rules_engine/Readme.md
---
# rules-engine-django

## Constraints
- Implement only issue #94 (Django Integration) on top of Core 1 (#92) and Core 2 (#93) merged on `main` (`9ad4384`).
- Keep `core/libraries/rules_engine/__init__.py` and all of `core/libraries/rules_engine/core/` free of Django imports; do not modify `core/libraries/rules_engine/core/`.
- Tenant-only app registered in `core/config/settings/base_models.py` (`PROJECT_APPS`, `DJANGO_TENANT_PRIVATE_APPS`), swappable via `RULES_ENGINE_RULE_MODEL`.
- Inherit `BaseSemanticVersionModel, DeletionTrackingModel` (not deprecated `BaseVersioningModel`).
- Subclass `CoreAdminBase` for Django Admin (`AGENTS.md` rule 16); use `factory_boy` factory with `get_rule_model()` (`AGENTS.md` rule 15).
- No Redis compiled cache, no persistent execution history, no visual builder UI (#95), no domain integration.
- Multi-agent relay: Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent.
- Small single-purpose functions; full type annotations with `TYPE_CHECKING`; Google-style docstrings.
- Do not push unless explicitly asked.

## Goal
Deliver tenant-scoped rule persistence, lifecycle/authoring services, bounded LRU compiled-plan caching, `RuleEngineService`, startup registry bootstrap, server-side permissions, basic `CoreAdminBase` admin/forms, safe observability, and comprehensive tests for issue #94.

## Decisions
- D1: `AbstractRuleEngineRules(BaseSemanticVersionModel, DeletionTrackingModel)`.
- D2: Swappable `RuleEngineRules` (`swappable = "RULES_ENGINE_RULE_MODEL"`), tenant-only app, migrations in `sample_project/db_migrations/rules_engine/`.
- D3: `core/libraries/rules_engine/__init__.py` stays Django-free; lazy `get_rule_model()` in `model_access.py`.
- D4: `name` normalized `.strip().lower()`. Latest = `PUBLISHED` + `is_removed=False` by `-version_major, -version_minor, -version_patch`. Explicit = `PUBLISHED`/`RETIRED` + `is_removed=False`.
- D5: `RuleEngineService.execute()` returns `{"rule_response", "name", "version", "id"}`; `execute_rule()` delegates to `execute()["rule_response"]`.
- D6: Process-local thread-safe LRU `CompiledRuleCache` keyed by `(schema_name, rule_id, engine_revision, content_digest)`. Always resolve DB record first; bypass cache for drafts/unsaved dry-runs.
- D7: Immutability enforced on `save()`, custom manager/queryset (blocking bulk writes on non-drafts), authoring service, and admin/forms.
- D8: Revision token optimistic concurrency + `transaction.atomic()`/`select_for_update()` on lifecycle writes.
- D9: Branch `feature/94-rules-engine-django` off `origin/main` (`9ad4384`). Generate migrations; back up DB (`make db-dump`) before `make m`/`make ms` if Docker DB is up.
- D10: Relay: Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent.

## Design
- `core/libraries/rules_engine/Readme.md#data-model-er`
- `core/libraries/rules_engine/Readme.md#state-machine-fsm`
- `core/libraries/rules_engine/Readme.md#flows`
- `core/libraries/rules_engine/Readme.md#public-interface`
- `core/libraries/rules_engine/Readme.md#settings`
- `core/libraries/rules_engine/Readme.md#permissions`
- `core/libraries/rules_engine/Readme.md#gotchas`

## Reuse
- `core/libraries/rules_engine/core/` (`RuleEngine`, `CompiledRule`, `RuleEngineError`, `ValidationIssue`, `TraceCollector`, `TraceLevel`, `validate_definition`, `JSONLimits`, default registry builders)
- `core/utils/models/base_models/version_base.py` (`BaseSemanticVersionModel`)
- `core/utils/models/soft_delete.py` (`DeletionTrackingModel`)
- `core/utils/admin/base.py` (`CoreAdminBase`)
- `core/libraries/swappable_settings/` (`BaseSettings`, `Settings` descriptors)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `core/libraries/rules_engine/exceptions.py` (new) | Typed Django-layer exceptions |
| A | `core/libraries/rules_engine/app_settings.py` (new) | `RulesEngineSettings(BaseSettings)` descriptors |
| A | `core/libraries/rules_engine/runtime.py` (new) | Lazy settings accessor and helper utilities |
| A | `core/libraries/rules_engine/model_access.py` (new) | Lazy `get_rule_model()` helper |
| B | `core/libraries/rules_engine/models_abstract.py` (new) | `RuleStatus`, `RuleQuerySet`, `RuleManager`, `AbstractRuleEngineRules` |
| B | `core/libraries/rules_engine/models.py` (new) | Swappable concrete `RuleEngineRules` |
| B | `core/libraries/rules_engine/apps.py` (new) | `RulesEngineConfig` with idempotent `ready()` |
| B | `core/libraries/rules_engine/registrations.py` (new) | Idempotent registry bootstrap, revision hash, coordinated freeze |
| C | `core/libraries/rules_engine/permissions.py` (new) | Permission codenames and server-side `authorize_*` guards |
| C | `core/libraries/rules_engine/cache.py` (new) | Thread-safe bounded LRU `CompiledRuleCache` |
| C | `core/libraries/rules_engine/repositories.py` (new) | Tenant-scoped `RuleRepository` + revision token helpers |
| D | `core/libraries/rules_engine/services.py` (new) | `RuleEngineService` (`execute`, `execute_rule`) + safe logging |
| D | `core/libraries/rules_engine/authoring.py` (new) | `RuleAuthoringService` (CRUD/lifecycle, validate, components, dry_run) |
| E | `core/libraries/rules_engine/forms.py` (new) | Admin/maintenance form with JSON bounds and revision checks |
| E | `core/libraries/rules_engine/admin.py` (new) | `RuleEngineRulesAdmin(CoreAdminBase)` |
| E | `core/libraries/rules_engine/factories.py` (new) | `RuleEngineRulesFactory` |
| F | `core/config/settings/base_models.py` | Register `RULES_ENGINE_APP` and `RULES_ENGINE_RULE_MODEL` (tenant-only) |
| F | `sample_project/config/settings/local.py`, `sample_project/config/settings/test.py` | Add `"rules_engine"` to `MIGRATION_MODULES` |
| F | `sample_project/db_migrations/rules_engine/` (new) | Generated initial migration |
| G | `core/libraries/rules_engine/tests/django/` (new) | Unit, tenant isolation, lifecycle, concurrency, cache, permissions, dry-run, logging, and shared-fixture integration tests |
| H | `core/libraries/rules_engine/Readme.md` | Verified against code by testing-docstring agent |

## E2E flows
- Publish & execute: `create_draft` -> `update_draft` -> `validate_draft` -> `publish` -> `RuleEngineService.execute()` / `execute_rule()` with Parent Reference Fixtures 1, 2, 3.
- Tenant isolation: same `(name, version)` with different configs in two tenant schemas execute independently with zero cross-tenant DB or cache leakage.
- Lifecycle & concurrency: stale revision rejected, published edit rejected, retired excluded from latest yet executable explicitly, removed rejected, concurrent same-version creation returns typed conflict error.
- Dry-run & trace: draft/selected/candidate dry-run returns matching output and safe bounded trace (including failure trace) without modifying DB state.

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A–F | strong |
| testing-docstring | Change list sections G–H plus docstring & annotation audit across new Django modules | mid |
| reviewer | Read-only review against this file, `Readme.md`, `backend-code-style`, and gates | strong |

## Risks and compatibility
- Core pure-Python tests (`359 passed`) and zero-Django import must remain green.
- Never alter `core/libraries/rules_engine/core/` or `core/libraries/rules_engine/__init__.py`.
- `sample_project` migrations: run `make db-dump` before `make m`/`make ms`; report if Docker DB is unavailable or stale.

## Definition of done
- [x] All modules in Change list sections A–F implemented with `core/libraries/rules_engine/__init__.py` and `core/` remaining Django-free - evidence: commit `87ba507`, empty diff on `__init__.py` & `core/`, `env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine.core"` exit 0
- [x] Migrations generated in `sample_project/db_migrations/rules_engine/` (and DB backup recorded if migrations applied) - evidence: `/backups/all_databases_20270101_075422.sql`, `sample_project/db_migrations/rules_engine/0001_initial.py`, `make m && make ms` exit 0
- [x] Unit, tenant-isolation, lifecycle, concurrency, repository/service, cache, permissions, dry-run, logging, and shared-fixture integration tests pass - evidence: `make t TEST_DIR=core/libraries/rules_engine/tests/django` (`54 passed in 1.69s`)
- [x] Existing Core pure-Python tests still pass (`-p no:django`) - evidence: `poetry run pytest core/libraries/rules_engine/tests/core -p no:django -o addopts="" -q` (`359 passed, 1 warning in 0.51s`)
- [x] Every new/changed function and class has Google-style docstrings and full type annotations - evidence: audited across all 16 Django modules in `7d60055` (`repositories.py`, `authoring.py`) and clean `pre-commit`
- [x] `core/libraries/rules_engine/Readme.md` verified against code (`status: verified`) - evidence: `verified-against: e985606 2027-01-01`, `python3 scripts/check_docs.py core/libraries/rules_engine/Readme.md --phase done` exit 0
- [x] `docs/rules-engine-django/handoff.md` passes `python3 scripts/check_handoff.py docs/rules-engine-django/handoff.md --phase done` - evidence: passed at closeout
- [x] Read-only reviewer reports zero must-fix findings in `docs/rules-engine-django/handoff.md` - evidence: 2 must-fix and 3 should-fix findings reported in review, all resolved in `e985606` and `e4feee4`
- [x] `poetry run pre-commit run --files ...` passes on all changed files - evidence: passed on `d427a3f`, `87ba507`, `7d60055`, `e985606`, and `e4feee4`

## Not doing
- Interactive admin UI views/templates/JS (#95), Redis compiled cache, persistent execution history, consumer version pinning, maker-checker approval, domain integrations.

## Handoff notes
<!-- Role notes appended here in sequence -->
<!-- implementer -> testing-docstring: -->
- Implemented Change list sections A–F on branch `feature/94-rules-engine-django`; `core/libraries/rules_engine/__init__.py` and `core/` remain untouched and Django-free (`env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine.core"` exits 0).
- Core pure-Python tests pass: `poetry run pytest core/libraries/rules_engine/tests/core -p no:django -o addopts="" -q` (`359 passed, 1 warning in 0.60s`).
- DB backup saved to `/backups/all_databases_20270101_075422.sql` before running `make mm APP_LABEL=rules_engine`, `make m`, and `make ms`; generated `sample_project/db_migrations/rules_engine/0001_initial.py`.
- Shortened index/constraint names in `models_abstract.py` to `%(app_label)s_rule_lookup_idx` and `%(app_label)s_rule_uniq_semver` to satisfy Django's 30-char `models.E034` check.
- Testing-docstring should cover sections G–H (including `tests/django/` suites for tenant isolation, lifecycle, concurrency, cache, permissions, dry-run, safe logging, and shared fixtures) and verify `core/libraries/rules_engine/Readme.md` against the code.
<!-- testing-docstring -> reviewer: -->
- Added 51 Django integration tests under `core/libraries/rules_engine/tests/django/` using `RuleEngineRulesFactory` and reusing `core.tests.conftest._provision_tenant`; `make t TEST_DIR=core/libraries/rules_engine/tests/django` passes (`51 passed in 1.79s`).
- Existing Core pure-Python tests still pass: `poetry run pytest core/libraries/rules_engine/tests/core -p no:django -o addopts="" -q` (`359 passed, 1 warning in 0.51s`); `core/libraries/rules_engine/__init__.py` and `core/` remain untouched.
- Audited all 16 new Django modules for Google-style docstrings and full `TYPE_CHECKING`-safe annotations; added missing `Raises:` sections in `repositories.py` and `authoring.py` (zero behavior changes).
- Verified `core/libraries/rules_engine/Readme.md` against commit `87ba507` and marked `status: verified` (`verified-against: 87ba507 2027-01-01`); `python3 scripts/check_docs.py core/libraries/rules_engine/Readme.md --phase done` exits 0.
- No production bugs found during testing. Ready for read-only reviewer sign-off.
<!-- reviewer -> orchestrator (rework resolved): -->
- Read-only review caught 2 must-fix gaps: `RuleQuerySet.delete()` / `RuleEngineRulesAdmin.delete_queryset()` lacked bulk-delete guards, and `forms.py:_check_existing_instance()` skipped revision-token comparison when blank.
- Should-fix items: extract shared guard helpers in `authoring.py`, add `# why` comment on `typing.cast` in `model_access.py`, wrap `_SETTINGS_INSTANCE` reset in a fixture/helper in `test_permissions_admin_registrations.py`, and finalize `handoff.md` (`evidence:`, `Retro`, `status: done`).
- Rework commits `e985606` (implementer) and `e4feee4` (testing-docstring) resolved all findings and brought the Django suite to `54 passed in 1.69s`.

## Retro
- Executed full Tier L multi-agent relay for #94: implementer (`87ba507`) -> testing-docstring (`7d60055`) -> read-only reviewer -> implementer rework (`e985606`) -> testing-docstring rework (`e4feee4`).
- The dedicated read-only reviewer caught two real security/concurrency bugs missed by the first test pass: unguarded bulk delete (`RuleQuerySet.delete()` / `delete_queryset()`) and blank `revision_token` bypass in `forms.py`.
- Both fixes were landed cleanly with focused regression tests; final counts are `54 passed` (Django integration) and `359 passed` (Core pure-Python).
- Note: `ruff` is not installed directly in the host Poetry venv (pre-commit runs its own pinned ruff hook and passed on every commit).
- Not run: full repo `make t` suite (scoped to `core/libraries/rules_engine/tests/django` + `tests/core`).
