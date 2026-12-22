---
kind: <app | library | util | service | config>
status: draft
verified-against:
---
# <Module Name>

<!-- READ FIRST. Human- and agent-facing specification of what this module does and exposes. Target 40-100 lines. Omit any section that does not apply (for example, omit State Machine if the module has no stateful lifecycle, or ER if it has no models) — never write "N/A". At planning time, set status: draft. After implementation, the finisher/docs role verifies every section against the code and sets status: verified and verified-against: <short-sha> <YYYY-MM-DD>. -->

## Purpose
<!-- 2-3 sentences: the module's architectural role, schema placement (public/tenant/both), and what it deliberately does NOT do. -->

## Data Model (ER)
<!-- Omit if this module defines no models. List each model (one line: abstract class, swappable key, purpose) and include a Mermaid erDiagram showing relationships. -->

| Model | Swappable Key | Schema | Role |
| --- | --- | --- | --- |
| `AbstractExample` | `APP_EXAMPLE_MODEL` | tenant | One-line purpose |

```mermaid
erDiagram
    EXAMPLE ||--o{ ITEM : contains
```

## State Machine (FSM)
<!-- Omit if this module has no stateful status transitions. Include a Mermaid stateDiagram-v2 AND a transition table so Tester/Finisher can write one test per valid and invalid row. -->

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Active : activate()
    Active --> Archived : archive()
```

| From | Event / Action | To | Guard / Side Effect |
| --- | --- | --- | --- |
| `Draft` | `activate()` | `Active` | Validates required fields |
| `Active` | `archive()` | `Archived` | Rejects if open items exist |

## Flows
<!-- Omit if this module has no multi-step request/async flows. Name each flow (matching E2E flows in handoff.md) and show the sequence or flowchart. -->

```mermaid
flowchart LR
    Request["API Request"] --> Validate["Validate & Save"] --> Queue["queue_task()"]
```

## Public Interface
<!-- Endpoints (method, path, permissions), module getters, manager/QuerySet helpers, services, and Celery tasks/crons. -->

| Surface | Signature / Path | Notes |
| --- | --- | --- |
| Getter | `get_example_model()` | Exported from `__init__.py` |
| Endpoint | `POST /api/examples/` | Authenticated tenant user; returns `201` |

## Settings
<!-- Omit if this module has no app_settings.py. List key, descriptor type (Settings / Constance / Configuration), Python type, and default. -->

| Key | Descriptor | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `EXAMPLE_ENABLED` | `Settings` | `bool` | `True` | Enable feature |

## Gotchas
<!-- Non-obvious behaviour only: schema context assumptions, ordering constraints, async idempotency, known legacy notes. -->
-
