---
slug: rules-engine-foundations
tier: L
status: approved
date: 2027-01-01
approved-by: user
---
# rules-engine-foundations — Analysis

## Goal
Deliver the pure-Python foundation primitives for the generic declarative rule engine (issue #92, parent #35) in `core/libraries/rules_engine/`, with zero Django or domain-app dependencies, so Core Engine 2 (#93), Django Integration (#94), and Interactive Admin (#95) can build on stable, tested contracts.

## Context & Reuse
- Existing libraries in `core/libraries/` (`admin_settings`, `app_resolver`, `seeder`, `swappable_settings`) follow a flat layout, strict app decoupling (never import `core.apps.*`), isolated tests under `core/libraries/<name>/tests/`, and fail-fast validation without defensive fallback ladders.
- `jsonschema` (`4.26.0`) is already locked in `poetry.lock` (transitive via `drf-spectacular`); declaring it directly in `pyproject.toml` avoids adding a new dependency while giving full Draft 2020-12 support.
- No existing AST expression evaluator, path resolver, working-memory container, or generic frozen metadata registry exists in the repository.

## Decisions
- D1: Place the library flat at `core/libraries/rules_engine/` with modules `types.py`, `exceptions.py`, `registries/`, `expressions/`, `memory/`, `schemas/`, and `tests/` — matches sibling libraries and keeps zero Django imports.
- D2: Declare `jsonschema (>=4.26.0,<5.0.0)` explicitly in `pyproject.toml` and use Draft 2020-12 with local-only `$ref` resolution (rejecting remote refs), bounded schema size/depth, and no `default` materialization — reuses an already-locked package without inventing a custom JSON Schema validator or coupling to `django_jsonform`.
- D3: Use parametrized `pytest` test suites (unit, negative, security, and concurrency) with no new `hypothesis` dev dependency for v1 — keeps dependency footprint minimal while covering required scenarios.
- D4: Enforce strict boolean semantics (`and`, `or`, `not`, and ternary tests require `bool`), reject `bool` as numeric, reject non-finite floats (`NaN`, `Infinity`), and allow replacing `facts`/`output` roots only with a JSON object (`dict`) — prevents silent coercion and alias/type bugs.
- D5: Provide configurable frozen limit dataclasses (`ExpressionLimits`, `JSONLimits`, `SchemaLimits`) with strict defaults and shared `Budget` counter-name constants in `types.py` (`EXPRESSION_OPERATIONS`, `ALLOCATIONS`, `COLLECTION_ITEMS`) — lets Core 2 (#93) share exact contracts and override caps via settings later.
- D6: Registry uses deep-copied immutable metadata views and rejects duplicate IDs, unknown IDs, invalid metadata, and post-freeze mutations — guarantees deterministic, serializable metadata across workers and safe test isolation.

## Concerns
| Concern | Plan |
| --- | --- |
| **Failure policy** | Shared exception hierarchy rooted at `RuleEngineError` with optional structured `ValidationIssue` entries (JSON Pointer paths). Preserve `__cause__` internally; public messages never include sensitive input values. Fail fast on invalid syntax, unknown IDs, missing paths, type mismatches, non-JSON values, and limit violations. |
| **Logging & PII** | Library never logs inputs, payloads, or secret values; error details omit raw instance values by default. |
| **Compatibility & settings** | Pure Python library with no `app_settings.py`, no Django settings, and no DB access. Exposes stable `JSONValue`, `Path`, `ReadOnlyMemory`, `Budget`, `ExpressionEngine`, `JSONSchemaValidator`, `Registry`, and exception types for downstream #93/#94/#95. |

## Tradeoffs & Alternatives Considered
- **Nested `core/libraries/rules_engine/core/` layout**: rejected because sibling libraries (`seeder`, `app_resolver`, `swappable_settings`) are flat and Django integration (#94) will live in its own app or subpackage.
- **Custom JSON Schema validator**: rejected because `jsonschema` 4.26.0 is already in `poetry.lock` and implements Draft 2020-12 spec semantics accurately.
- **Adding `hypothesis` now**: deferred to keep v1 dev dependencies minimal; parametrized edge/security tests cover the required matrix.
- **Allowing `eval()`/`exec()` or Python bytecode compilation**: rejected for security; AST is validated with a positive allowlist and evaluated by a custom recursive interpreter.

## Not doing
- Workflow compilation, state navigation, inference strategies, action execution, conflict policies, mutation journal, concrete execution budget implementation, and tracing (owned by #93).
- Django models, migrations, tenant-scoped repositories, caching, permissions, DRF APIs, and basic admin (owned by #94).
- Interactive visual rule authoring UI and debugger (owned by #95).
- Domain-specific functions, remote schema loading, comprehensions, exponentiation/bitwise operators, slices, custom grammar preprocessing, exact `Decimal` semantics, and async evaluation.
