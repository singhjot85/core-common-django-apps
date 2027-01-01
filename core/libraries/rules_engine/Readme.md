---
kind: library
status: verified
verified-against: e985606 2027-01-01
---
# Rules Engine

## Purpose
Declarative, versioned, tenant-scoped rule engine library app under `core.libraries.rules_engine`. Pure-Python Core 1 (`#92`) and Core 2 (`#93`) live under `core/libraries/rules_engine/core/` with zero Django dependencies. The outer package root provides Django integration (`#94`): swappable tenant-local persistence, version resolution, publication lifecycle, process-local compiled-plan caching, authoring/dry-run services, permissions, startup registry bootstrap, and basic `CoreAdminBase` administration.

## Data Model (ER)
```mermaid
erDiagram
    RULE_ENGINE_RULES {
        uuid id PK
        string name
        text description
        json input_schema
        json output_schema
        json rule
        json context
        string status "draft | published | retired"
        int version_major
        int version_minor
        int version_patch
        string version
        bool is_removed
        uuid removed_by_id FK
        datetime created
        datetime modified
    }
```

Uniqueness constraint on `(name, version_major, version_minor, version_patch)` per tenant schema (including retired and removed rows). Composite index on `(name, status, -version_major, -version_minor, -version_patch)` supports fast numeric latest-version lookup.

## State Machine (FSM)
### Rule Lifecycle (Django)
```mermaid
stateDiagram-v2
    [*] --> draft : create_draft / clone_version
    draft --> draft : update_draft (revision token check)
    draft --> published : publish (full validation + atomic lock)
    published --> retired : retire
    published --> draft : clone_version (new row/version)
    retired --> draft : clone_version (new row/version)
```

### Rule Execution (Core)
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
    Caller["Application caller"] --> Service["RuleEngineService.execute()"]
    Admin["Admin / future UI"] --> Authoring["RuleAuthoringService"]
    Service --> Repo["RuleRepository (tenant-scoped)"]
    Authoring --> Repo
    Repo --> DB[("Current tenant schema")]
    Service --> Cache["CompiledRuleCache (bounded LRU)"]
    Cache --> Core["RuleEngine (core/)"]
    Authoring --> Core
    Core --> Out["JSON output / typed errors / bounded trace"]
```

## Public Interface
### Django Integration (`core/libraries/rules_engine/`)
| Surface | Path | Notes |
| --- | --- | --- |
| Package root | `__init__.py` | Intentionally Django-free so `core` imports without settings |
| Abstract & concrete model | `models_abstract.py`, `models.py` | `RuleStatus`, `AbstractRuleEngineRules`, swappable `RuleEngineRules` |
| Lazy model accessor | `model_access.py` | `get_rule_model()` resolves `settings.RULES_ENGINE_RULE_MODEL` |
| Settings | `app_settings.py`, `runtime.py` | `RulesEngineSettings(BaseSettings)` descriptors & runtime access |
| Errors | `exceptions.py` | Typed resolution, tenancy, immutability, concurrency, lifecycle, permission errors |
| Registry bootstrap | `registrations.py` | Idempotent startup registration & coordinated `freeze_rule_registries()` |
| Permissions | `permissions.py` | Permission codenames and server-side `authorize_*` guards |
| Compiled cache | `cache.py` | Thread-safe bounded LRU keyed by `(schema, rule_id, revision, digest)` |
| Repository | `repositories.py` | Tenant-scoped resolution, numeric ordering, revision tokens |
| Execution service | `services.py` | `RuleEngineService.execute()` and `execute_rule()` |
| Authoring service | `authoring.py` | `list_versions`, `get_version`, `create_draft`, `clone_version`, `update_draft`, `validate_draft`, `publish`, `retire`, `remove`, `list_components`, `dry_run` |
| Admin & forms | `admin.py`, `forms.py` | `RuleEngineRulesAdmin(CoreAdminBase)` for maintenance lifecycle |
| Test factory | `factories.py` | `RuleEngineRulesFactory` using dynamic `get_rule_model()` |

### Pure-Python Core (`core/libraries/rules_engine/core/`)
| Surface | Path | Notes |
| --- | --- | --- |
| Core types & exceptions | `core/types.py`, `core/exceptions.py` | `JSONValue`, `Path`, `ValidationIssue`, `Budget`, `RuleEngineError` hierarchy |
| Generic registry & functions | `core/registries/` | `ComponentMetadata`, `Registry[T]`, `build_default_function_registry()` |
| Expressions | `core/expressions/` | `ExpressionLimits`, `CompiledExpression`, `ExpressionEngine` |
| Paths & working memory | `core/memory/` | `parse_path()`, `normalize_path()`, `WorkingMemory`, `ReadOnlyMemoryView` |
| JSON & Schemas | `core/schemas/` | `JSONLimits`, `SchemaLimits`, `validate_json_value()`, `JSONSchemaValidator` |
| Budget & context | `core/budget.py`, `core/context.py` | `ExecutionLimits`, `ExecutionLimitsOverride`, `ExecutionBudget`, `ExecutionContext`, `ActionContext` |
| Tracing | `core/tracing/` | `TraceLevel` (`OFF`, `BASIC`, `DEBUG`), `TraceEvent`, `TraceCollector` |
| Conflicts & mutations | `core/conflicts/`, `core/mutations/` | `last_write_win`, `first_write_win`, `raise_on_conflict`; visit-local `MutationManager` |
| Actions | `core/actions/` | `set`, `append`, `append_unique`, `extend`, `increment`, `merge`, `remove`, `raise` |
| Inference & transitions | `core/inference/`, `core/transitions/` | `sequential`, `first_match`; `ordered_first_match` |
| Validation & compiler | `core/validation/`, `core/compiler.py` | `validate_definition()`, immutable `CompiledRule`, `RuleCompiler` |
| Executor & Facade | `core/executor.py`, `core/engine.py` | `WorkflowExecutor`, `RuleEngine` |

## Settings
Declared on `RulesEngineSettings(BaseSettings)` in `app_settings.py` (prefix `RULES_ENGINE_SETTINGS`):
| Key | Default | Purpose |
| --- | --- | --- |
| `COMPILED_CACHE_MAX_SIZE` | `128` | Max entries in process-local LRU compiled-plan cache |
| `MAX_DRY_RUN_PAYLOAD_BYTES` | `131072` | Byte cap for authoring dry-run payloads |
| `MAX_SNAPSHOT_BYTES` | `524288` | Byte cap for saved/candidate rule definition JSON snapshots |

## Permissions
Enforced server-side in `RuleAuthoringService` and Django Admin:
- Standard Django codenames: `view_ruleenginerules`, `add_ruleenginerules`, `change_ruleenginerules`, `delete_ruleenginerules`
- Custom codenames: `evaluate_rule`, `debug_rule`, `publish_rule`, `retire_rule`

## Gotchas
- **Keep `__init__.py` Django-free**: importing `core.libraries.rules_engine.core` must never require Django configuration; use `model_access.get_rule_model()`.
- **No public-schema fallback**: `RuleRepository` rejects missing or `public` schemas with `RuleTenantContextError`.
- **Published/retired immutability**: executable fields cannot be edited in place; queryset `update()`, `bulk_update()`, and `bulk_create()` on published/retired rows are blocked at the manager/queryset layer.
- **Drafts never execute in production**: latest lookup only matches `PUBLISHED` + `is_removed=False`; explicit lookup allows `PUBLISHED` or `RETIRED` (`is_removed=False`).
- **Safe logging only**: logs record identifiers, timings, cache hits, and error types — never raw payloads, outputs, configs, or full traces.
- **Core invariants**: `bool` is rejected by numeric ops; `None` vs `MISSING` sentinel; deep-copy alias isolation; visit-local conflict history; token-tuple overlap; tightening-only execution limits; non-fatal trace truncation.
