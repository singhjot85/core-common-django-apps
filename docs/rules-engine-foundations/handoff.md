---
slug: rules-engine-foundations
tier: L
status: done
date: 2027-01-01
analysis: docs/rules-engine-foundations/analysis.md
readme: core/libraries/rules_engine/Readme.md
---
# rules-engine-foundations

## Constraints
- "I think the task specified to use core/ to structure the core of engine, the outer root will be used by django"
- "don't target other tasks for now, this task should only work on #92 issue, so start again with fresh context, and this task is a L that means each #92, #93 will be seperate L task, so launch multi-agent cycle for this individual #92 task"
- "Proper Docstring, tests, and code-strucrture"
- "Clean and DRY code"
- "Group and Strucuture code in apt. classes, files"
- "core-fundamentals take precendence, gh tasks only define structure and give examples"
- Do not push unless explicitly asked.

## Goal
Deliver the pure-Python Core Rule Engine Foundations (issue #92 only) cleanly structured under `core/libraries/rules_engine/core/`, with DRY shared helpers, full docstrings and type annotations, isolated tests under `core/libraries/rules_engine/tests/core/`, and a verified Readme.

## Decisions
- D1: All pure-Python foundation modules live under `core/libraries/rules_engine/core/`; tests under `core/libraries/rules_engine/tests/core/`; outer root reserved for Django.
- D2: Declare `jsonschema (>=4.26.0,<5.0.0)` in `pyproject.toml`; use Draft 2020-12, local-only `$ref`, bounded size/depth, no `default` materialization.
- D3: Parametrized `pytest` tests (no new `hypothesis` dev dependency for v1).
- D4: Strict `bool` conditions, reject `bool` as numeric, reject `NaN`/`Infinity`, allow replacing `facts`/`output` roots only with `dict`.
- D5: Configurable frozen limit dataclasses and shared `Budget` counter constants in `core/types.py`.
- D6: Defensive deep-copy metadata in `Registry[T]` with duplicate rejection and permanent `freeze()`.
- D7: DRY shared helpers (no duplicated `is_number`, JSON-compatibility checks, or JSON Pointer escaping across modules); clean class/module grouping; Xenon/ruff clean.

## Design
- `core/libraries/rules_engine/Readme.md#flows`
- `core/libraries/rules_engine/Readme.md#public-interface`
- `core/libraries/rules_engine/Readme.md#gotchas`

## Reuse
- `pyproject.toml` (`jsonschema 4.26.0` already locked)
- `core/libraries/Readme.md` (library conventions and active libraries table)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `pyproject.toml` | Declare `jsonschema (>=4.26.0,<5.0.0)` directly |
| A | `core/libraries/rules_engine/__init__.py` (new) | Minimal outer package marker reserved for Django |
| A | `core/libraries/rules_engine/core/__init__.py` (new) | Public re-exports for pure-Python foundations |
| A | `core/libraries/rules_engine/core/types.py` (new) | `JSONValue`, `Path`, `ValidationIssue`, `ReadOnlyMemory`, `Budget`, counter constants |
| A | `core/libraries/rules_engine/core/exceptions.py` (new) | Full `RuleEngineError` exception hierarchy with structured issues |
| B | `core/libraries/rules_engine/core/schemas/__init__.py` (new) | Schemas package exports |
| B | `core/libraries/rules_engine/core/schemas/json_validation.py` (new) | `JSONLimits`, `escape_json_pointer()`, `join_json_pointer()`, `is_finite_number()`, `validate_json_value()` |
| B | `core/libraries/rules_engine/core/schemas/validator.py` (new) | `SchemaLimits`, `CompiledSchema`, `JSONSchemaValidator` |
| C | `core/libraries/rules_engine/core/registries/__init__.py` (new) | Registry package exports |
| C | `core/libraries/rules_engine/core/registries/registry.py` (new) | Generic `Registry[T]` and immutable `ComponentMetadata` (reuses `validate_json_value`) |
| C | `core/libraries/rules_engine/core/registries/functions.py` (new) | `FunctionSpec`, built-in pure functions (reuses `is_finite_number`) |
| D | `core/libraries/rules_engine/core/memory/__init__.py` (new) | Memory package exports |
| D | `core/libraries/rules_engine/core/memory/paths.py` (new) | Path parser, normalizer, resolver, validated write/delete |
| D | `core/libraries/rules_engine/core/memory/working_memory.py` (new) | `WorkingMemory` and `ReadOnlyMemoryView` |
| E | `core/libraries/rules_engine/core/expressions/__init__.py` (new) | Expressions package exports |
| E | `core/libraries/rules_engine/core/expressions/limits.py` (new) | `ExpressionLimits` and pre-parse/int checks |
| E | `core/libraries/rules_engine/core/expressions/operators.py` (new) | Strict typed binary, unary, and comparison operators (reuses `is_finite_number`) |
| E | `core/libraries/rules_engine/core/expressions/compiler.py` (new) | Allowlist AST validator and `CompiledExpression` |
| E | `core/libraries/rules_engine/core/expressions/evaluator.py` (new) | Custom recursive evaluator and `ExpressionEngine` |
| F | `core/libraries/rules_engine/tests/__init__.py` (new) | Test package marker |
| F | `core/libraries/rules_engine/tests/core/__init__.py` (new) | Core test package marker |
| F | `core/libraries/rules_engine/tests/core/conftest.py` (new) | Shared fake `Budget` and test fixtures |
| F | `core/libraries/rules_engine/tests/core/test_registries.py` (new) | Registry and built-in function tests |
| F | `core/libraries/rules_engine/tests/core/test_paths.py` (new) | Path parser/resolver/write/delete tests |
| F | `core/libraries/rules_engine/tests/core/test_working_memory.py` (new) | Working memory and isolation tests |
| F | `core/libraries/rules_engine/tests/core/test_schemas.py` (new) | JSON bounds and Draft 2020-12 schema tests |
| F | `core/libraries/rules_engine/tests/core/test_expressions.py` (new) | Compiler and evaluator semantics tests |
| F | `core/libraries/rules_engine/tests/core/test_security.py` (new) | AST attack surface and limit enforcement tests |
| F | `core/libraries/rules_engine/tests/core/test_concurrency.py` (new) | Multi-threaded read/eval isolation tests |
| G | `core/libraries/Readme.md` | Register `rules_engine` in active libraries table |
| G | `core/libraries/rules_engine/Readme.md` (new) | Module specification (verified by docs role) |

## E2E flows
- Expression compile & evaluate flow: `ExpressionEngine.compile()` → `ExpressionEngine.evaluate()` with `ReadOnlyMemoryView`, frozen `FunctionRegistry`, and fake `Budget` (zero Django imports).

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A–E (refactor moved files to `core/` imports + DRY cleanup + minimal outer `__init__.py`) and `core/libraries/Readme.md` | strong |
| tester | Change list section F (update imports, expand missing edge/error coverage, verify tests can fail) | mid |
| docs | Docstring/annotation audit on diff and `Readme.md` verification | cheap |
| reviewer | Read-only review against this file, `Readme.md`, `backend-code-style`, and gates | strong |

## Risks and compatibility
- Outer `core/libraries/rules_engine/` root stays empty of #92 core modules so Django integration can occupy it cleanly later.
- Zero Django imports must remain verified (`env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine.core"`).

## Definition of done
- [x] Unit, negative, security, and concurrency tests in `core/libraries/rules_engine/tests/core/` pass - evidence: `218 passed in 0.61s`, `-p no:django`, no `DJANGO_SETTINGS_MODULE`
- [x] Plain-Python import check passes without Django settings or DB (`env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine.core"`) - evidence: `IMPORT_OK`
- [x] DRY check: no duplicated `is_number`, JSON-compatibility walker, or JSON Pointer escaper across modules - evidence: canonical helpers live in `core/schemas/json_validation.py`, reused in `registry.py`, `functions.py`, `operators.py`, `validator.py`
- [x] Every new or changed function has a docstring and full type annotations - evidence: `poetry run pre-commit run --files ...` passed (ruff-lint, ruff-format, Xenon, detect-secrets)
- [x] `core/libraries/rules_engine/Readme.md` verified against the code - evidence: `python3 scripts/check_docs.py core/libraries/rules_engine/Readme.md --phase done` passed (`status: verified`, `verified-against: 7311c3f 2027-01-01`)
- [x] `docs/rules-engine-foundations/handoff.md` passes `python3 scripts/check_handoff.py docs/rules-engine-foundations/handoff.md --phase done` - evidence: passed at closeout
- [x] Diff coverage reported for changed lines - evidence: `poetry run pytest --override-ini="addopts=-vv --tb=short" -p no:django --cov=core/libraries/rules_engine/core --cov-report=term-missing core/libraries/rules_engine/tests/core/` (`98%` total branch coverage, 13 files at 100%)

## Not doing
- Workflow execution, inference, actions, conflicts, mutation journal, concrete budget, tracing, Django models/services/admin/UI, or domain-specific functions.

## Handoff notes
<!-- implementer -> tester: -->
- Added minimal `core/libraries/rules_engine/__init__.py` (no eager imports, reserved for Django); all pure-Python modules use `core.libraries.rules_engine.core.*` imports.
- Consolidated DRY helpers in `core/schemas/json_validation.py` (`is_finite_number`, `escape_json_pointer`, `join_json_pointer`, `validate_json_value`) and exported them from `core/schemas/__init__.py` and `core/__init__.py`.
- Reused `validate_json_value` in `registries/registry.py`, `is_finite_number` in `registries/functions.py` and `expressions/operators.py`, and `escape_json_pointer`/`join_json_pointer` in `schemas/validator.py`.
- Replaced long `if/elif` chains in `compiler.py` (`_ASTValidator.validate`) and `evaluator.py` (`_Evaluator._dispatch`) with handler dispatch maps.
- Update test imports under `tests/core/` to `core.libraries.rules_engine.core.*` and note `registry.py` now raises `validate_json_value` messages/issues (using `RuleValidationError` with JSON Pointer paths like `/parameter_schema/...`).
<!-- tester -> docs: -->
- Added `core/libraries/rules_engine/tests/core/__init__.py` and migrated all test imports under `tests/core/` to `core.libraries.rules_engine.core.*` (including `FakeBudget` from `core.libraries.rules_engine.tests.core.conftest`).
- Expanded parametrized unit, negative, edge, and security coverage across `operators.py`, `compiler.py`, `evaluator.py`, `paths.py`, `registry.py`, `functions.py`, `validator.py`, `json_validation.py`, and `working_memory.py` (including RFC 6901 `~`/`/` pointer escaping, chained-comparison single-eval/short-circuiting, allocation bombs, non-finite float literals, and `ComponentMetadata` validation).
- Updated `test_non_json_metadata_rejected` to match `validate_json_value` messages and `/parameter_schema/...` + `/capabilities/...` JSON Pointer issue paths.
- Verified zero-Django import (`IMPORT_OK`) and `218 passed` with `98%` total branch coverage (13 files at 100%; remaining 4 files at 95–99%).
- No production bugs found; no files outside `core/libraries/rules_engine/tests/` and `handoff.md` modified.
<!-- docs -> reviewer: -->
- Audited docstrings and type annotations across `core/libraries/rules_engine/__init__.py` and all 17 modules under `core/libraries/rules_engine/core/`: opening/closing `"""` on separate lines, imperative summaries ending with `.`, and full parameter/return annotations are consistent throughout.
- Fixed one missing `Raises:` entry in `core/libraries/rules_engine/core/schemas/validator.py` (`JSONSchemaValidator.compile` now documents `ExecutionLimitExceeded` raised by `validate_json_value` on schema structural limits).
- Verified every public symbol, path, flow, and gotcha in `core/libraries/rules_engine/Readme.md` against the code and updated frontmatter to `status: verified` and `verified-against: 7311c3f 2027-01-01`.
- Passed `check_docs.py` on both `Readme.md` (`--phase done`) and `analysis.md` (`--handoff handoff.md`), plus `py_compile` and `pre-commit` on edited files.
<!-- reviewer -> orchestrator: -->
- STATUS: done; zero must-fix findings; verified `core/` layout, minimal outer `__init__.py`, zero Django imports, DRY shared helpers, annotations, and Readme match.
- Should-fix (non-blocking, deferred): `_JSONChecker.check()` (6 returns) and `_ASTValidator._validate_constant()` (5 returns) exceed 4-return ceiling (flat type dispatch).
- Should-fix (non-blocking, deferred): cache `_recursive_handlers()` / `_node_handlers()` dispatch dicts in `__init__`; extract shared dict/list leaf check in `paths.py`; add `# why` comments to `# type: ignore` lines in test files.

## Retro
- Executed full Tier L multi-agent relay on #92: implementer (`48c558b`) -> tester (`7311c3f`) -> docs (`b6ccb10`) -> read-only reviewer (0 must-fix).
- Initial pass placed modules flat at `core/libraries/rules_engine/` and was restructured cleanly under `core/` per user feedback before launching the relay.
- Tester raised branch coverage from 87% to 98% (218 tests, 13 files at 100%) with zero production bugs found.
- Pre-commit (ruff, format, Xenon, detect-secrets) and doc/handoff phase-done gates passed cleanly.
- Not run: full Django `make t` suite (pure-Python library with zero Django imports).
