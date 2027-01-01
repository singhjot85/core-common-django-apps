---
kind: library
status: verified
verified-against: 262d5d8 2027-01-01
---
# Rules Engine Core

## Purpose
Pure-Python declarative rule engine housed under `core.libraries.rules_engine.core` so the outer `core.libraries.rules_engine` package root stays reserved for Django integration. Core 1 (`#92`) provides types, exceptions, generic registries, safe AST expressions, working memory, and JSON Schema validation. Core 2 (`#93`) adds DSL validation, workflow compilation, inference strategies, registry-based actions, policy-aware mutations, transitions, execution budgets, bounded tracing, and the public `RuleEngine` facade. Zero Django, database, or domain-app dependencies.

## State Machine (FSM)
```mermaid
stateDiagram-v2
    [*] --> InputValidation
    InputValidation --> StateEntry : valid input
    InputValidation --> Failed : InputValidationError
    StateEntry --> Inference : charge visit, reset conflict history
    StateEntry --> Failed : ExecutionLimitExceeded
    Inference --> TerminalCheck : execute strategy rules & actions
    Inference --> Failed : RuleEngineError
    TerminalCheck --> OutputValidation : terminal == true
    TerminalCheck --> TransitionResolution : terminal == false
    TransitionResolution --> StateEntry : single valid next state
    TransitionResolution --> Failed : TransitionResolutionError
    OutputValidation --> [*] : valid output
    OutputValidation --> Failed : OutputValidationError / ExecutionLimitExceeded
    Failed --> [*]
```

## Flows
```mermaid
flowchart TD
    DSL["Rule DSL + schemas + config"] --> Compile["RuleEngine.compile()"]
    Compile --> Validate["Structure, schema, component, expr, graph, limits"]
    Validate --> Plan["Immutable CompiledRule"]
    Plan --> Run["RuleEngine.run(compiled, payload, limits, trace)"]
    Run --> Ctx["ExecutionContext (WorkingMemory + Budget + MutationManager + Trace)"]
    Ctx --> Infer["InferenceRegistry (sequential / first_match)"]
    Infer --> Expr["ExpressionEngine (ReadOnlyMemoryView)"]
    Infer --> Action["ActionRegistry (ActionContext facade)"]
    Action --> Mut["MutationManager + ConflictPolicy"]
    Mut --> Mem["WorkingMemory (_write / _delete)"]
    Ctx --> Trans["TransitionRegistry (ordered_first_match)"]
    Ctx --> Out["Output schema + JSON bounds validation"]
```

## Public Interface
All modules live under `core/libraries/rules_engine/core/`.

| Surface | Path | Notes |
| --- | --- | --- |
| Core types & exceptions | `core/types.py`, `core/exceptions.py` | `JSONValue`, `Path`, `ValidationIssue`, `Budget`, `RuleEngineError` hierarchy |
| Generic registry & functions | `core/registries/` | `ComponentMetadata`, `Registry[T]`, `build_default_function_registry()` |
| Expressions | `core/expressions/` | `ExpressionLimits`, `CompiledExpression`, `ExpressionEngine` |
| Paths & working memory | `core/memory/` | `parse_path()`, `normalize_path()`, `WorkingMemory`, `ReadOnlyMemoryView` |
| JSON & Schemas | `core/schemas/` | `JSONLimits`, `SchemaLimits`, `validate_json_value()`, `JSONSchemaValidator` |
| Budget & limits | `core/budget.py` | `ExecutionLimits`, `ExecutionLimitsOverride`, `ExecutionBudget` |
| Context | `core/context.py` | `ExecutionContext`, `ActionContext` (restricted mutation facade) |
| Tracing | `core/tracing/` | `TraceLevel` (`OFF`, `BASIC`, `DEBUG`), `TraceEvent`, `TraceCollector` |
| Conflicts | `core/conflicts/` | `MISSING`, `Mutation`, `MutationDecision`, `BaseConflictPolicy`, `paths_overlap()`, `last_write_win`, `first_write_win`, `raise_on_conflict` |
| Mutations | `core/mutations/` | `MutationManager` (visit-local journal, policy enforcement, budget/JSON checks) |
| Actions | `core/actions/` | `BaseAction`, `CompiledAction`, built-ins: `set`, `append`, `append_unique`, `extend`, `increment`, `merge`, `remove`, `raise` |
| Inference | `core/inference/` | `BaseInferenceStrategy`, `sequential` (default), `first_match` |
| Transitions | `core/transitions/` | `BaseTransitionPolicy`, `ordered_first_match` (default) |
| Validation | `core/validation/` | `validate_definition()` returning RFC 6901 `ValidationIssue` diagnostics |
| Compiler | `core/compiler.py` | `CompiledRule`, `CompiledState`, `CompiledAtomicRule`, `CompiledTransition`, `RuleCompiler` |
| Executor & Facade | `core/executor.py`, `core/engine.py` | `WorkflowExecutor`, `RuleEngine` (`compile`, `run`, `execute`, `validate_definition`) |

## Extension Registries
Custom components are trusted startup code registered against Core 1 `Registry[T]` instances before calling `freeze()`.
- **Actions** (`BaseAction`): implement `validate()`, `compile()`, and `execute(context, action)`. Mutate state exclusively via `ActionContext`.
- **Inference** (`BaseInferenceStrategy`): implement `validate()` and `execute(state, context)`.
- **Transitions** (`BaseTransitionPolicy`): implement `validate()`, `destinations()`, and `resolve(state, context)`.
- **Conflict policies** (`BaseConflictPolicy`): implement `resolve(proposed, history) -> MutationDecision`.

## Gotchas
- **Boolean vs numeric**: `bool` is a subclass of `int`; operators, numeric functions, and `increment` reject `bool`.
- **Null vs missing**: `None` is a valid JSON value; absent keys/indices raise `PathNotFoundError` and use the internal `MISSING` sentinel in mutation records.
- **Alias isolation**: `WorkingMemory` deep-copies on init, read, write, and snapshot; `CompiledRule` stores immutable mappings/tuples with zero runtime state.
- **Visit-local conflict history**: conflict journal resets on every state entry (including loop revisits); memory and trace persist for the invocation.
- **Token-tuple overlap**: conflict overlap checks normalized path tuples (`output.a` does not overlap `output.ab`); list `remove` records at containing-list scope.
- **Limits never loosen**: rule-level and caller `ExecutionLimitsOverride` values may only tighten hard caps.
- **Trace is non-fatal**: trace count/byte overflow sets `truncated=True` without changing results or disabling execution budgets.
- **Outer root reserved**: keep Django-free engine modules under `core/libraries/rules_engine/core/`.
