---
slug: rules-engine-foundations
tier: L
status: implementing
date: 2027-01-01
analysis: docs/rules-engine-foundations/analysis.md
readme: core/libraries/rules_engine/Readme.md
---
# rules-engine-foundations

## Constraints
- "We need to implement: https://github.com/singhjot85/core-common-django-apps/issues/35"
- "start with #92 for this session and PR"
- "each sub-issue will be a seperate session and seperate PR; so work accordingly"
- "I would prefer a new library rules_engine and implement there"

## Goal
Implement the pure-Python Core Rule Engine Foundations (#92) under `core/libraries/rules_engine/` with full unit, negative, security, and concurrency tests, zero Django dependencies, and verified documentation.

## Decisions
- D1: Flat package layout at `core/libraries/rules_engine/` with zero Django imports.
- D2: Declare `jsonschema (>=4.26.0,<5.0.0)` in `pyproject.toml`; use Draft 2020-12, local-only `$ref`, bounded size/depth, no `default` materialization.
- D3: Parametrized `pytest` tests (no new `hypothesis` dev dependency for v1).
- D4: Strict `bool` conditions, reject `bool` as numeric, reject `NaN`/`Infinity`, allow replacing `facts`/`output` roots only with `dict`.
- D5: Configurable frozen limit dataclasses and shared `Budget` counter-name constants in `types.py`.
- D6: Defensive deep-copy metadata in `Registry[T]` with duplicate rejection and permanent `freeze()`.

## Design
- `core/libraries/rules_engine/Readme.md#flows`
- `core/libraries/rules_engine/Readme.md#public-interface`
- `core/libraries/rules_engine/Readme.md#gotchas`

## Reuse
- `pyproject.toml` (already has `jsonschema 4.26.0` in `poetry.lock`)
- `core/libraries/Readme.md` (library conventions and active libraries table)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `pyproject.toml` | Declare `jsonschema (>=4.26.0,<5.0.0)` directly |
| A | `core/libraries/rules_engine/__init__.py` (new) | Public re-exports for foundations package |
| A | `core/libraries/rules_engine/types.py` (new) | `JSONValue`, `Path`, `ValidationIssue`, `ReadOnlyMemory`, `Budget`, counter constants |
| A | `core/libraries/rules_engine/exceptions.py` (new) | Full `RuleEngineError` exception hierarchy with structured issues |
| B | `core/libraries/rules_engine/registries/__init__.py` (new) | Registry package exports |
| B | `core/libraries/rules_engine/registries/registry.py` (new) | Generic `Registry[T]` and immutable `ComponentMetadata` |
| B | `core/libraries/rules_engine/registries/functions.py` (new) | `FunctionSpec`, built-in pure functions, `build_default_function_registry()` |
| C | `core/libraries/rules_engine/schemas/__init__.py` (new) | Schemas package exports |
| C | `core/libraries/rules_engine/schemas/json_validation.py` (new) | `JSONLimits` and strict JSON value validation/bounds checks |
| C | `core/libraries/rules_engine/schemas/validator.py` (new) | `SchemaLimits`, `CompiledSchema`, `JSONSchemaValidator` |
| D | `core/libraries/rules_engine/memory/__init__.py` (new) | Memory package exports |
| D | `core/libraries/rules_engine/memory/paths.py` (new) | Path parser, normalizer, resolver, validated write/delete |
| D | `core/libraries/rules_engine/memory/working_memory.py` (new) | `WorkingMemory` and `ReadOnlyMemoryView` |
| E | `core/libraries/rules_engine/expressions/__init__.py` (new) | Expressions package exports |
| E | `core/libraries/rules_engine/expressions/limits.py` (new) | `ExpressionLimits` and pre-parse/AST checks |
| E | `core/libraries/rules_engine/expressions/operators.py` (new) | Strict typed binary, unary, and comparison operators |
| E | `core/libraries/rules_engine/expressions/compiler.py` (new) | Allowlist AST validator and `CompiledExpression` |
| E | `core/libraries/rules_engine/expressions/evaluator.py` (new) | Custom recursive evaluator and `ExpressionEngine` |
| F | `core/libraries/rules_engine/tests/conftest.py` (new) | Shared fake `Budget` and test fixtures |
| F | `core/libraries/rules_engine/tests/test_registries.py` (new) | Registry and built-in function tests |
| F | `core/libraries/rules_engine/tests/test_paths.py` (new) | Path parser/resolver/write/delete tests |
| F | `core/libraries/rules_engine/tests/test_working_memory.py` (new) | Working memory and isolation tests |
| F | `core/libraries/rules_engine/tests/test_schemas.py` (new) | JSON bounds and Draft 2020-12 schema tests |
| F | `core/libraries/rules_engine/tests/test_expressions.py` (new) | Compiler and evaluator semantics tests |
| F | `core/libraries/rules_engine/tests/test_security.py` (new) | AST attack surface and limit enforcement tests |
| F | `core/libraries/rules_engine/tests/test_concurrency.py` (new) | Multi-threaded read/eval isolation tests |
| G | `core/libraries/Readme.md` | Register `rules_engine` in active libraries table |
| G | `core/libraries/rules_engine/Readme.md` (new) | Module specification (verified after implementation) |

## E2E flows
- Expression compile & evaluate flow: `ExpressionEngine.compile()` → `ExpressionEngine.evaluate()` with `ReadOnlyMemoryView`, frozen `FunctionRegistry`, and fake `Budget` (no Django).

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A–E and G | strong |
| tester | Change list section F (unit, negative, security, concurrency tests) | mid |
| docs | Docstring and type audit, Readme verification | cheap |
| reviewer | Read-only review against this file and the Readme design | strong |

## Risks and compatibility
- Public contracts (`types.py`, `exceptions.py`, `Registry`, `ExpressionEngine`, `JSONSchemaValidator`, `WorkingMemory`, `Budget` counter constants) are consumed by #93, #94, and #95.
- Zero Django imports must remain intact: verify by importing `core.libraries.rules_engine` without `DJANGO_SETTINGS_MODULE`.

## Definition of done
- [ ] Unit, negative, security, and concurrency tests in `core/libraries/rules_engine/tests/` pass
- [ ] Plain-Python import check passes without Django settings or DB (`env -u DJANGO_SETTINGS_MODULE poetry run python -c "import core.libraries.rules_engine"`)
- [ ] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean)
- [ ] `core/libraries/rules_engine/Readme.md` verified against the code: `python3 scripts/check_docs.py core/libraries/rules_engine/Readme.md --phase done`
- [ ] `poetry run pre-commit run --all-files` clean (or scoped to changed files if unrelated pre-existing issues exist)
- [ ] Tests pass via `make t TEST_DIR=core/libraries/rules_engine/tests` (or plain `pytest` if Docker is unavailable)
- [ ] Diff coverage reported for changed lines (`poetry run diff-cover` or `make cov-xml && make diff-cover`)

## Not doing
- Workflow compiler/executor, inference, actions, conflicts, mutation journal, concrete budget, tracing (#93).
- Django models, migrations, repositories, services, cache, permissions, basic admin (#94).
- Interactive visual rule authoring UI (#95).
- Domain-specific functions, remote `$ref`, comprehensions, bitwise/exponentiation ops, slices, `Decimal` math, async evaluation.

## Handoff notes
<!-- implementer -> tester: -->
<!-- tester -> docs: -->
<!-- docs -> reviewer: -->
<!-- reviewer -> orchestrator: -->

## Retro
