---
slug: rules-engine-execution
tier: L
status: approved
date: 2027-01-01
approved-by: user
---
# rules-engine-execution — Analysis

## Goal
Deliver the pure-Python Core Rule Engine Execution layer for issue #93 (`Core Engine — 2: Execution`) under `core/libraries/rules_engine/core/`, built on Core 1 foundations (`#92`), with zero Django, database, or domain-app dependencies.

## Context & Reuse
- Core 1 (`core/libraries/rules_engine/core/`) is merged on `main` (`016338b`) and provides `types.py`, `exceptions.py`, `registries/`, `expressions/`, `memory/`, and `schemas/`.
- All pure-Python execution modules live under `core/libraries/rules_engine/core/` and tests under `core/libraries/rules_engine/tests/core/`. The outer `core/libraries/rules_engine/` package root remains minimal and reserved for Django integration (`#94`).
- Project rules (`AGENTS.md`, `backend-code-style`, `backend-doc-string`, `backend-pytest`) take precedence over illustrative snippets in GitHub issues #35 and #93.

## Decisions
- D1: Keep all Core 2 modules under `core/libraries/rules_engine/core/` (`budget.py`, `context.py`, `compiler.py`, `executor.py`, `engine.py`, `actions/`, `conflicts/`, `mutations/`, `inference/`, `transitions/`, `validation/`, `tracing/`) and tests under `core/libraries/rules_engine/tests/core/`.
- D2: Ship all 8 recommended built-in actions (`set`, `append`, `append_unique`, `extend`, `increment`, `merge`, `remove`, `raise`) registered via `build_default_action_registry()`.
- D3: Ship `last_write_win` (default), `first_write_win`, and `raise_on_conflict` conflict policies registered via `build_default_conflict_policy_registry()`. Conflict history is visit-local and reset on every state entry (including loop revisits).
- D4: Ship `sequential` (default) and `first_match` inference strategies, and `ordered_first_match` (default) transition policy. All registries use Core 1 `Registry[T]` with `ComponentMetadata` and are frozen for default execution.
- D5: Enforce token-tuple path overlap (exact, ancestor, descendant) for conflict detection—never string-prefix matching. Collection actions (`append`, `append_unique`, `extend`, `merge`) write at container scope; `remove` on a list index records the mutation at its containing list scope.
- D6: Enforce mandatory cooperative `ExecutionLimits` (hard caps cannot be raised by rule-level or caller overrides) via `ExecutionBudget` implementing Core 1's `Budget` protocol. Trace truncation sets `truncated=True` without failing execution or disabling execution budgets.
- D7: Use immutable compiled plans (`frozen=True` dataclasses, `MappingProxyType`, tuples, deep-copied config/defaults) with zero mutable runtime state so parallel calls can safely share a single `CompiledRule`.
- D8: Relay runs as Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent on branch `feature/93-rules-engine-execution`.

## Concerns
| Concern | Plan |
| --- | --- |
| **Failure policy** | `validate_definition()` collects independent `ValidationIssue` entries (RFC 6901 JSON Pointers). `compile()` raises `InvalidDefinitionError` with attached issues. Runtime fails fast with typed `RuleEngineError` subclasses (`InputValidationError`, `OutputValidationError`, `ExpressionEvaluationError`, `ActionExecutionError`, `MutationConflictError`, `TransitionResolutionError`, `ExecutionLimitExceeded`) and never returns partial output. |
| **Logging & PII** | Zero logging of payloads, inputs, or secrets. `TraceCollector` supports optional `redactor` callable, enforces bounded event count and byte size, and omits raw full input/config dumps. |
| **Compatibility & settings** | Pure Python with zero Django settings, ORM, cache, or domain-app imports. Extends `core.libraries.rules_engine.core.__init__` with additive exports. |
| **Async & retries** | Synchronous, in-memory execution only. No Celery tasks, I/O, or retry loops. |
| **Concurrency** | `CompiledRule` stores no invocation state; each `run()` allocates isolated `WorkingMemory`, `MutationManager`, `ExecutionBudget`, `ExecutionContext`, and `TraceCollector`. |

## Tradeoffs & Alternatives Considered
- **Only `last_write_win` conflict policy**: rejected in favor of shipping `last_write_win`, `first_write_win`, and `raise_on_conflict` so Reference Fixture 3 and reject semantics work out of the box.
- **String-prefix conflict comparison**: rejected because `output.a` would falsely overlap `output.ab`; canonical token tuples prevent false positives.
- **Raising on trace overflow**: rejected because trace is an observer; truncating diagnostics with `truncated=True` preserves production result determinism.

## Not doing
- Django models, repositories, services, cache, permissions, admin, or interactive UI (`#94`, `#95`).
- Forward chaining, persistent workflow instances, async execution, timers, retries, or domain-specific rules.
