---
slug: rules-engine-foundations
tier: L
status: approved
date: 2027-01-01
approved-by: user
---
# rules-engine-foundations — Analysis

## Goal
Deliver the pure-Python foundation primitives for issue #92 (`Core Engine — 1: Foundations`) inside `core/libraries/rules_engine/core/`, with zero Django or domain-app dependencies. The outer `core/libraries/rules_engine/` package root is reserved for future Django integration and is left clean in this task.

## Context & Reuse
- Existing libraries in `core/libraries/` (`admin_settings`, `app_resolver`, `seeder`, `swappable_settings`) enforce zero app coupling (never import `core.apps.*`), isolated tests under `core/libraries/<name>/tests/`, and fail-fast validation without defensive fallback ladders.
- `jsonschema` (`4.26.0`) is already locked in `poetry.lock` (transitive via `drf-spectacular`); declaring it directly in `pyproject.toml` reuses a locked package for Draft 2020-12 validation.
- Project fundamentals (`AGENTS.md`, `backend-code-style`, `backend-doc-string`, `backend-pytest`) take precedence over illustrative snippets in GitHub issue #92.

## Decisions
- D1: Structure all pure-Python foundation modules under `core/libraries/rules_engine/core/` (`types.py`, `exceptions.py`, `registries/`, `expressions/`, `memory/`, `schemas/`) and tests under `core/libraries/rules_engine/tests/core/`. Keep the outer `core/libraries/rules_engine/` root minimal (reserved for Django integration in a separate task).
- D2: Declare `jsonschema (>=4.26.0,<5.0.0)` explicitly in `pyproject.toml` and use Draft 2020-12 with local-only `$ref` resolution (rejecting remote refs), bounded schema size/depth, and no `default` materialization.
- D3: Use parametrized `pytest` test suites (unit, negative, security, and concurrency) with no new `hypothesis` dev dependency for v1.
- D4: Enforce strict boolean semantics (`and`, `or`, `not`, and ternary tests require `bool`), reject `bool` as numeric, reject non-finite floats (`NaN`, `Infinity`), and allow replacing `facts`/`output` roots only with a JSON object (`dict`).
- D5: Provide configurable frozen limit dataclasses (`ExpressionLimits`, `JSONLimits`, `SchemaLimits`) with shared `Budget` counter-name constants in `core/types.py` (`BUDGET_EXPRESSION_OPERATIONS`, `BUDGET_ALLOCATIONS`, `BUDGET_COLLECTION_ITEMS`).
- D6: Registry uses deep-copied immutable metadata views and rejects duplicate IDs, mismatched names/kinds, invalid metadata, and post-freeze mutations.
- D7: Eliminate duplicated logic across modules (DRY shared JSON/number/pointer helpers in one canonical home rather than copying across `registries`, `expressions`, and `schemas`), keep functions small and single-purpose (Xenon/radon green), and group related code into apt classes and modules.

## Concerns
| Concern | Plan |
| --- | --- |
| **Failure policy** | Shared exception hierarchy rooted at `RuleEngineError` with optional structured `ValidationIssue` entries (JSON Pointer paths). Preserve `__cause__` internally; public messages never include sensitive input values. Fail fast on invalid syntax, unknown IDs, missing paths, type mismatches, non-JSON values, and limit violations. |
| **Logging & PII** | Library never logs inputs, payloads, or secret values; error details omit raw instance values by default. |
| **Compatibility & settings** | Pure Python subpackage with no `app_settings.py`, no Django settings, and no DB access. Core #92 exports stable public contracts from `core.libraries.rules_engine.core`. |

## Tradeoffs & Alternatives Considered
- **Flat `core/libraries/rules_engine/` layout**: rejected per user feedback; the outer root is reserved for Django integration so pure Python stays cleanly isolated under `core/`.
- **Duplicated numeric/JSON helpers per module**: rejected in favor of shared DRY helpers so validation rules have one source of truth.
- **Custom JSON Schema validator**: rejected because `jsonschema` 4.26.0 is already in `poetry.lock`.
- **Adding `hypothesis` now**: deferred to keep v1 dev dependencies minimal.
- **Allowing `eval()`/`exec()` or Python bytecode compilation**: rejected for security.

## Not doing
- Anything outside issue #92 (no workflow execution, inference, actions, conflict policies, mutation journal, concrete budget, tracing, Django models, admin, UI, or domain-specific functions).
