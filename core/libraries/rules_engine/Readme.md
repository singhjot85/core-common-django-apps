---
kind: library
status: draft
verified-against:
---
# Rules Engine Foundations

## Purpose
Pure-Python foundational primitives for the generic declarative rule engine (`core.libraries.rules_engine`). It provides shared types and exceptions, a generic frozen component registry, a safe AST-based expression compiler and interpreter, path parsing and isolated working memory, and strict JSON/JSON Schema validation. It has zero Django, database, or domain-app dependencies and deliberately excludes workflow execution, inference, actions, tracing, persistence, and UI (owned by #93, #94, and #95).

## Flows
```mermaid
flowchart TD
    Source["Expression string"] --> Compile["ExpressionEngine.compile()"]
    Compile --> Parse["ast.parse(mode='eval')"]
    Parse --> Allowlist["Allowlist + ExpressionLimits"]
    Allowlist --> Plan["CompiledExpression (immutable)"]
    Plan --> Eval["ExpressionEngine.evaluate()"]
    Eval --> Mem["ReadOnlyMemory (copy-on-read)"]
    Eval --> Reg["FunctionRegistry (frozen)"]
    Eval --> Budget["Budget protocol (from Core 2)"]
    Eval --> Out["JSONValue or typed RuleEngineError"]
```

## Public Interface
| Surface | Signature / Path | Notes |
| --- | --- | --- |
| Core types | `types.py` | `JSONValue`, `Path`, `ValidationIssue`, `ReadOnlyMemory`, `Budget`, `BUDGET_EXPRESSION_OPERATIONS`, `BUDGET_ALLOCATIONS`, `BUDGET_COLLECTION_ITEMS` |
| Exceptions | `exceptions.py` | `RuleEngineError` hierarchy (`RuleResolutionError`, `RuleValidationError`, `RuleExecutionError` and all #92/#35 subtypes) |
| Registry | `registries/registry.py` | `ComponentMetadata`, `Registry[T]` with `register()`, `resolve()`, `describe()`, `freeze()` |
| Functions | `registries/functions.py` | `FunctionSpec`, `build_default_function_registry()` (`len`, `sum`, `min`, `max`, `abs`, `between`, `contains`, `coalesce`) |
| Expressions | `expressions/` | `ExpressionLimits`, `CompiledExpression`, `ExpressionEngine`, `compile_expression()`, `evaluate_expression()` |
| Paths | `memory/paths.py` | `NAMESPACES`, `parse_path()`, `normalize_path()`, `resolve_path()`, `apply_validated_write()`, `apply_validated_delete()` |
| Working memory | `memory/working_memory.py` | `WorkingMemory`, `ReadOnlyMemoryView` (4 namespaces: `input`, `config`, `facts`, `output`; deep-copy isolation) |
| JSON & Schemas | `schemas/` | `JSONLimits`, `SchemaLimits`, `validate_json_value()`, `CompiledSchema`, `JSONSchemaValidator` (Draft 2020-12, local refs only) |

## Gotchas
- **Boolean vs numeric**: `bool` is a subclass of `int` in Python; operators and numeric functions explicitly reject `bool`.
- **Null vs missing**: a present `None` value is valid and handled by `coalesce(None, fallback)`; a missing key or out-of-range index always raises `PathNotFoundError`.
- **Alias isolation**: `WorkingMemory` deep-copies on init, read, write, and snapshot, and `ReadOnlyMemoryView` exposes only `read()`.
- **No `default` injection**: `JSONSchemaValidator` validates instances without mutating them or materializing JSON Schema `default` annotations.
- **Registry immutability**: `ComponentMetadata` dictionaries are defensively deep-copied on registration and `describe()`, and `freeze()` blocks further registration permanently.
- **No remote `$ref`**: schemas containing external/remote `$ref` URIs are rejected at compile time.
