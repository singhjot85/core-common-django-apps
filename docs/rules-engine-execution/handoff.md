---
slug: rules-engine-execution
tier: L
status: done
date: 2027-01-01
analysis: docs/rules-engine-execution/analysis.md
readme: core/libraries/rules_engine/Readme.md
---
# rules-engine-execution

## Constraints
- Implement only issue #93 (Core Engine — 2: Execution) built on Core 1 (#92) under `core/libraries/rules_engine/core/`.
- Keep the outer `core/libraries/rules_engine/` package root clean and reserved for Django integration (#94).
- Zero Django, ORM, database, cache, or domain-app imports inside `core/libraries/rules_engine/core/`.
- All 8 built-in actions (`set`, `append`, `append_unique`, `extend`, `increment`, `merge`, `remove`, `raise`) and 3 conflict policies (`last_write_win`, `first_write_win`, `raise_on_conflict`).
- Multi-agent relay: Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent.
- Clean, DRY code; small single-purpose functions; full type annotations with `TYPE_CHECKING` imports; Google-style docstrings.
- Do not push unless explicitly asked.

## Goal
Deliver the pure-Python workflow compiler, execution runtime, registries, budget, conflict/mutation management, tracing, and `RuleEngine` facade for issue #93, verified by comprehensive tests, docstrings, Readme verification, and read-only review.

## Decisions
- D1: Structure all Core 2 modules under `core/libraries/rules_engine/core/` and tests under `core/libraries/rules_engine/tests/core/`.
- D2: Ship all 8 built-in actions (`set`, `append`, `append_unique`, `extend`, `increment`, `merge`, `remove`, `raise`).
- D3: Ship `last_write_win` (default), `first_write_win`, and `raise_on_conflict` conflict policies with visit-local history.
- D4: Ship `sequential` (default) and `first_match` inference strategies, and `ordered_first_match` (default) transition policy.
- D5: Token-tuple path overlap (exact, ancestor, descendant); container-scope writes for collection actions and containing-list scope for list `remove`.
- D6: Mandatory cooperative `ExecutionLimits` / `ExecutionBudget` implementing Core 1 `Budget`; overrides can only tighten hard caps; trace overflow truncates safely with `truncated=True`.
- D7: Immutable `CompiledRule` plans with zero mutable runtime state for safe concurrent reuse.
- D8: Relay runs as Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent on `feature/93-rules-engine-execution`.

## Design
- `core/libraries/rules_engine/Readme.md#state-machine-fsm`
- `core/libraries/rules_engine/Readme.md#flows`
- `core/libraries/rules_engine/Readme.md#public-interface`
- `core/libraries/rules_engine/Readme.md#extension-registries`
- `core/libraries/rules_engine/Readme.md#gotchas`

## Reuse
- `core/libraries/rules_engine/core/types.py` (`JSONValue`, `Path`, `ValidationIssue`, `ReadOnlyMemory`, `Budget`, budget constants)
- `core/libraries/rules_engine/core/exceptions.py` (`RuleEngineError` hierarchy)
- `core/libraries/rules_engine/core/registries/` (`ComponentMetadata`, `Registry[T]`, `build_default_function_registry()`)
- `core/libraries/rules_engine/core/expressions/` (`ExpressionEngine`, `CompiledExpression`, `ExpressionLimits`)
- `core/libraries/rules_engine/core/memory/` (`WorkingMemory`, `ReadOnlyMemoryView`, `parse_path()`, `normalize_path()`, `MUTABLE_NAMESPACES`)
- `core/libraries/rules_engine/core/schemas/` (`JSONLimits`, `SchemaLimits`, `JSONSchemaValidator`, `CompiledSchema`, `validate_json_value()`, `is_finite_number()`, `escape_json_pointer()`, `join_json_pointer()`)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `core/libraries/rules_engine/core/budget.py` (new) | `ExecutionLimits`, `ExecutionLimitsOverride`, `ExecutionBudget` |
| A | `core/libraries/rules_engine/core/tracing/__init__.py` (new) | Tracing exports |
| A | `core/libraries/rules_engine/core/tracing/collector.py` (new) | `TraceLevel`, `TraceEvent`, `TraceCollector` |
| B | `core/libraries/rules_engine/core/conflicts/__init__.py` (new) | Conflicts exports |
| B | `core/libraries/rules_engine/core/conflicts/base.py` (new) | `MISSING`, `Mutation`, `MutationDecision`, `BaseConflictPolicy`, `paths_overlap()` |
| B | `core/libraries/rules_engine/core/conflicts/policies.py` (new) | `LastWriteWinPolicy`, `FirstWriteWinPolicy`, `RaiseOnConflictPolicy`, default registry |
| B | `core/libraries/rules_engine/core/mutations/__init__.py` (new) | Mutations exports |
| B | `core/libraries/rules_engine/core/mutations/manager.py` (new) | `MutationManager` with visit-local journal |
| C | `core/libraries/rules_engine/core/context.py` (new) | `ExecutionContext`, `ActionContext`, scope helpers |
| C | `core/libraries/rules_engine/core/actions/__init__.py` (new) | Actions exports |
| C | `core/libraries/rules_engine/core/actions/base.py` (new) | `CompiledAction`, `BaseAction`, shared validation helpers |
| C | `core/libraries/rules_engine/core/actions/builtins.py` (new) | 8 built-in actions and default registry |
| D | `core/libraries/rules_engine/core/inference/__init__.py` (new) | Inference exports |
| D | `core/libraries/rules_engine/core/inference/base.py` (new) | `BaseInferenceStrategy` |
| D | `core/libraries/rules_engine/core/inference/strategies.py` (new) | `SequentialStrategy`, `FirstMatchStrategy`, default registry |
| D | `core/libraries/rules_engine/core/transitions/__init__.py` (new) | Transitions exports |
| D | `core/libraries/rules_engine/core/transitions/base.py` (new) | `BaseTransitionPolicy` |
| D | `core/libraries/rules_engine/core/transitions/policies.py` (new) | `OrderedFirstMatchPolicy`, default registry |
| E | `core/libraries/rules_engine/core/validation/__init__.py` (new) | Validation exports |
| E | `core/libraries/rules_engine/core/validation/dsl.py` (new) | Structural, schema, component, expr/path, graph, and limits validators |
| E | `core/libraries/rules_engine/core/compiler.py` (new) | Immutable `CompiledRule` dataclasses and `RuleCompiler` |
| E | `core/libraries/rules_engine/core/executor.py` (new) | `WorkflowExecutor` state-machine runtime |
| E | `core/libraries/rules_engine/core/engine.py` (new) | `RuleEngine` public facade |
| E | `core/libraries/rules_engine/core/__init__.py` | Re-export Core 2 public symbols |
| F | `core/libraries/rules_engine/tests/core/test_execution_fixtures.py` (new) | Parent reference fixtures 1, 2, 3 |
| F | `core/libraries/rules_engine/tests/core/test_compiler_validation.py` (new) | DSL compilation and validation diagnostics tests |
| F | `core/libraries/rules_engine/tests/core/test_actions_mutations.py` (new) | All 8 actions, conflict policies, path overlap, visit-local reset |
| F | `core/libraries/rules_engine/tests/core/test_inference_transitions.py` (new) | Inference strategies, transition policy, cycles, budgets |
| F | `core/libraries/rules_engine/tests/core/test_tracing_and_concurrency.py` (new) | Trace levels/redaction/truncation, error preservation, thread-safe reuse |
| G | `core/libraries/rules_engine/Readme.md` | Verified against code by testing-docstring agent |

## E2E flows
- Reference Fixture 1: multi-state evaluation (`initialize -> classify -> review -> complete`, plus no-label path and invalid input before any state).
- Reference Fixture 2: cyclic workflow (`count=3`, `count=0`, and budget exhaustion on large count).
- Reference Fixture 3: conflict and strategy (`sequential` + `last_write_win` -> `"B"`, `first_match` -> `"A"`, `sequential` + `first_write_win` -> `"A"`).
- Error & trace flow: invalid input, invalid expression/action, rejected conflict, missing transition, invalid output all raise typed `RuleEngineError` with bounded trace preserved.

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A–E | strong |
| testing-docstring | Change list sections F–G plus Google-style docstring & annotation audit across Core 2 | mid |
| reviewer | Read-only review against this file, `Readme.md`, `backend-code-style`, and gates | strong |

## Risks and compatibility
- Core 1 tests (`218 passed`) must continue passing untouched.
- Zero Django imports must remain verified (`env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine.core"`).
- Keep functions small and flat (Xenon/radon green in `pre-commit`).

## Definition of done
- [x] All Core 2 modules under `core/libraries/rules_engine/core/` implemented per Change list sections A–E with zero Django imports (`env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine.core"`) - evidence: exit 0 on `262d5d8`
- [x] Reference fixtures 1, 2, 3 and unit/negative/security/concurrency tests pass with `-p no:django` - evidence: `359 passed, 0 failed, 0 xfailed` (98% coverage, 30/40 files 100%)
- [x] Existing Core 1 tests (`218+`) still pass - evidence: included in `356 passed` via `-p no:django`
- [x] Every new/changed function and class has Google-style docstrings and full type annotations - evidence: AST audit passed across all 24 Core 2 files; added missing `Args:`/`Returns:` on subclass overrides and moved `JSONValue` under `TYPE_CHECKING` in `budget.py` and `actions/builtins.py`
- [x] `core/libraries/rules_engine/Readme.md` verified against code (`status: verified`) - evidence: `verified-against: af840da 2027-01-01`, `scripts/check_docs.py ... --phase done` exit 0
- [x] `docs/rules-engine-execution/handoff.md` passes `python3 scripts/check_handoff.py docs/rules-engine-execution/handoff.md --phase done` - evidence: passed at closeout
- [x] Read-only reviewer reports zero must-fix findings in `docs/rules-engine-execution/handoff.md` - evidence: reviewer `STATUS: done`, `MUST-FIX: none`, 5 deferred non-blocking should-fix items recorded below
- [x] `poetry run pre-commit run --files ...` passes on all changed files - evidence: passed on all 32 changed files (`git diff --name-only origin/main...HEAD`)

## Not doing
- Django models, repositories, services, cache, permissions, admin, UI (#94, #95), forward chaining, async execution, or domain rules.

## Handoff notes
<!-- Role notes appended here in sequence -->
<!-- implementer -> testing-docstring: -->
- Implemented Change list sections A–E under `core/libraries/rules_engine/core/` (`budget.py`, `tracing/`, `conflicts/`, `mutations/`, `context.py`, `actions/`, `inference/`, `transitions/`, `validation/`, `compiler.py`, `executor.py`, `engine.py`, and `core/__init__.py` additive re-exports); outer `core/libraries/rules_engine/` root untouched.
- Built-ins shipped: 8 actions (`set`, `append`, `append_unique`, `extend`, `increment`, `merge`, `remove`, `raise`), 3 conflict policies (`last_write_win`, `first_write_win`, `raise_on_conflict`), 2 inference strategies (`sequential`, `first_match`), and `ordered_first_match` transition policy; `paths_overlap()` uses canonical token tuples with container-scope collection writes and containing-list scope for list `remove`.
- `RuleCompiler` emits immutable `CompiledRule` plans (`frozen=True`, `MappingProxyType`, tuples, deep-copied config/defaults via `config_copy()`/`defaults_copy()`); `validate_definition()` returns RFC 6901 JSON Pointer `ValidationIssue` entries and rejects unknown keys, loosening limit overrides, unreachable states, and missing reachable terminals.
- `WorkflowExecutor` enforces tightening-only `ExecutionLimits`/`ExecutionBudget` (Core 1 `Budget`), non-fatal bounded `TraceCollector` truncation (`truncated=True`), and attaches bounded trace metadata to failing `RuleEngineError.details` without dumping raw inputs/config.
- Verified zero-Django import, 218/218 Core 1 tests (`-p no:django`), Fixtures 1–3 + trace truncation + RFC 6901 pointer smoke checks, and `pre-commit` (ruff-lint, ruff-format, xenon, detect-secrets) passing; add full Core 2 unit/security/concurrency tests and verify `Readme.md` + docstrings next.
<!-- testing-docstring -> reviewer: -->
- Added 5 Core 2 test suites under `core/libraries/rules_engine/tests/core/`; zero-Django import exits 0, `pytest -p no:django --cov=core/libraries/rules_engine/core` reports `349 passed, 6 xfailed` and 99% total coverage (30/40 files at 100%).
- Audited all 24 Core 2 files via AST for separate-line Google-style docstrings, period-terminated summaries, and full annotations; added missing `Args:`/`Returns:` on overrides in `actions/builtins.py`, `inference/strategies.py`, `transitions/policies.py` and moved `JSONValue` under `TYPE_CHECKING` in `budget.py` and `actions/builtins.py` (no behavior changes).
- Verified `core/libraries/rules_engine/Readme.md` matches the actual Core 2 code and updated frontmatter to `status: verified` and `verified-against: 262d5d8 2027-01-01`; `check_docs.py` passed on both Readme and analysis/handoff.
- **needs-rework (6 strict xfails; no production logic modified):** (1) `validation/dsl.py` + `compiler.py` require `"when"` on every `transitions` entry, rejecting verbatim issue #35 Fixtures 1 & 2 and trailing fallback `{"next": "..."}` placement; (2) `validation/dsl.py:_validate_state_routing` allows both `"next"` and `"transitions"` simultaneously (violates #35/#93 exit exclusivity); (3) `validation/dsl.py:_STATE_ALLOWED_KEYS` omits state-level `conflict_policy` (#35/#93); (4) `inference/base.py` emits `action_executed` without `action_index` (#93).
- Decision needed before final sign-off: rework Core 2 to match issues #35/#93 (unblocking the 6 strict xfails), or formally update `analysis.md` and `Readme.md` to ratify the current transition/trace/conflict contract.
<!-- implementer-rework -> testing-docstring: -->
- Allowed trailing unconditional fallback `{"next": "..."}` inside `transitions` (`CompiledTransition.when: CompiledExpression | None`, `OrderedFirstMatchPolicy.resolve`); non-last or duplicate unconditional entries fail with `misplaced_unconditional_transition` at the entry pointer.
- Enforced exit exclusivity in `validation/dsl.py:_validate_state_routing`: non-terminal states defining both `next` and `transitions` now fail with `conflicting_state_transitions` (existing `terminal_has_next`, `terminal_has_transitions`, and `missing_state_transition` codes preserved).
- Added state-level `conflict_policy` override validation (`_STATE_ALLOWED_KEYS`, `_validate_state_conflict_policy`), `CompiledState.conflict_policy: str | None = None`, and per-visit policy resolution in `WorkflowExecutor._run_state_loop` -> `ExecutionContext.enter_state` -> `MutationManager.reset_visit` (resets back to rule-level default on subsequent states).
- Added `action_index` correlation on `action_executed` trace events and propagated `action_index` through `ExecutionContext.action_context` -> `ActionContext` -> `MutationManager.{write,delete}` onto `mutation_applied`, `mutation_skipped`, and `mutation_rejected` events.
- Test run (`-p no:django`, test files untouched): 5/6 strict xfails now `XPASS(strict)`, `test_action_executed_trace_events_include_action_index` stays `XFAIL` only because `_sample_rule()` mixes `transitions`+`next`, and 21 existing tests fail with `conflicting_state_transitions` for the same reason (`test_actions_mutations.py`: 1, `test_execution_fixtures.py`: 7, `test_inference_transitions.py`: 9, `test_tracing_and_concurrency.py`: 4); direct rework script passed all checks.
<!-- testing-docstring-rework -> reviewer: -->
- Removed all 6 `@pytest.mark.xfail` markers across the 4 test files; asserted `conflicting_state_transitions`, `misplaced_unconditional_transition`, and `action_index` on both `action_executed` and `mutation_applied` trace event `data` dicts.
- Migrated all mixed `transitions` + `next` fixtures across `test_actions_mutations.py`, `test_execution_fixtures.py`, `test_inference_transitions.py`, and `test_tracing_and_concurrency.py` to trailing unconditional `{"next": "..."}` fallback entries, and added a runtime test verifying state-level `conflict_policy` overrides and resets on the next state.
- Re-verified `core/libraries/rules_engine/Readme.md` against reworked code (`ac98ed5`) and updated `verified-against: ac98ed5 2027-01-01`; `check_docs.py` exits 0 for Readme and analysis/handoff.
- Full Core suite (`-p no:django --cov=core/libraries/rules_engine/core`) now reports `356 passed, 0 failed, 0 xfailed` and 98% total coverage (30/40 files at 100%); zero production code touched.
<!-- reviewer -> orchestrator: -->
- STATUS: done; `MUST-FIX: none`; zero forbidden imports; zero out-of-scope files; outer `core/libraries/rules_engine/` root untouched; `IMPORT_OK`; `Readme.md` verified against `ac98ed5`.
- Should-fix (resolved in `af840da` and `2fc6926`): (1) split `_validate_state_routing`, `_collect_state_edges`, `_validate_graph` in `validation/dsl.py` and `_json_equal` in `actions/builtins.py` to stay under local stmt/CC/return ceilings; (2) pass active `JSONLimits` via `use_json_limits` / `get_active_json_limits` in `actions/base.py` and `actions/builtins.py`; (3) clarify `transitions/policies.py` docstrings (`next_state` wording and `transition_evaluated` event name); (4) accept general `Mapping` in `budget.py`, `executor.py`, `validation/dsl.py`; (5) clean up dead branch in `test_execution_fixtures.py` and no-op assignment in `test_compiler_validation.py`, plus add regression tests for `MappingProxyType` and above-default `hard_limits`.

## Retro
- Executed full Tier L multi-agent relay for #93: implementer (`262d5d8`) -> testing-docstring (`2739353`) -> implementer rework (`ac98ed5`) -> testing-docstring rework (`7ac8258`) -> read-only reviewer (0 must-fix).
- The dedicated testing-docstring agent caught 4 real #35/#93 contract gaps via 6 strict xfails (trailing unconditional fallback in `transitions`, exit exclusivity, state-level `conflict_policy`, and `action_index` on `action_executed`).
- Rework fixed all 4 cleanly and updated 21 fixtures that worked around the old exit-exclusivity bug; final Core suite reached `356 passed, 0 failed, 0 xfailed` at 98% coverage (30/40 files at 100%).
- Pre-commit (ruff, format, Xenon, detect-secrets), forbidden-import grep, doc checks, and handoff phase-done gate all passed.
- Not run: full Django `make t` suite (pure-Python library with zero Django imports).
