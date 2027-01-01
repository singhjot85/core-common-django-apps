---
kind: library
status: verified
verified-against: 7311c3f 2027-01-01
---
# Rules Engine Core Foundations

## Purpose
Pure-Python foundational primitives for the generic declarative rule engine, housed under `core.libraries.rules_engine.core` so the outer `core.libraries.rules_engine` package root stays reserved for Django integration. It provides shared types and exceptions, a generic frozen component registry, a safe AST-based expression compiler and interpreter, path parsing and isolated working memory, and strict JSON/JSON Schema validation. It has zero Django, database, or domain-app dependencies.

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
    Eval --> Budget["Budget protocol"]
    Eval --> Out["JSONValue or typed RuleEngineError"]
```

## Public Interface
All modules live under `core/libraries/rules_engine/core/`.

| Surface | Path | Notes |
| --- | --- | --- |
| Core types | `core/types.py` | `JSONValue`, `Path`, `ValidationIssue`, `ReadOnlyMemory`, `Budget`, budget counter constants |
| Exceptions | `core/exceptions.py` | `RuleEngineError` hierarchy (`RuleResolutionError`, `RuleValidationError`, `RuleExecutionError` and subtypes) |
| Registry | `core/registries/registry.py` | `ComponentMetadata`, `Registry[T]` with `register()`, `resolve()`, `describe()`, `freeze()` |
| Functions | `core/registries/functions.py` | `FunctionSpec`, `build_default_function_registry()` (`len`, `sum`, `min`, `max`, `abs`, `between`, `contains`, `coalesce`) |
| Expressions | `core/expressions/` | `ExpressionLimits`, `CompiledExpression`, `ExpressionEngine`, `compile_expression()`, `evaluate_expression()` |
| Paths | `core/memory/paths.py` | `NAMESPACES`, `parse_path()`, `normalize_path()`, `resolve_path()`, `apply_validated_write()`, `apply_validated_delete()` |
| Working memory | `core/memory/working_memory.py` | `WorkingMemory`, `ReadOnlyMemoryView` (4 namespaces: `input`, `config`, `facts`, `output`; deep-copy isolation) |
| JSON & Schemas | `core/schemas/` | `JSONLimits`, `SchemaLimits`, `validate_json_value()`, `escape_json_pointer()`, `CompiledSchema`, `JSONSchemaValidator` |

## Gotchas
- **Boolean vs numeric**: `bool` is a subclass of `int` in Python; operators and numeric functions explicitly reject `bool`.
- **Null vs missing**: a present `None` value is valid and handled by `coalesce(None, fallback)`; a missing key or out-of-range index always raises `PathNotFoundError`.
- **Alias isolation**: `WorkingMemory` deep-copies on init, read, write, and snapshot, and `ReadOnlyMemoryView` exposes only `read()`.
- **No `default` injection**: `JSONSchemaValidator` validates instances without mutating them or materializing JSON Schema `default` annotations.
- **Registry immutability**: `ComponentMetadata` dictionaries are defensively deep-copied on registration and `describe()`, and `freeze()` blocks further registration permanently.
- **No remote `$ref`**: schemas containing external/remote `$ref` URIs are rejected at compile time.
- **Outer root reserved**: do not place Django-free foundation modules directly in `core/libraries/rules_engine/`; keep them under `core/`.
