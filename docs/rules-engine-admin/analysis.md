---
slug: rules-engine-admin
tier: L
status: approved
date: 2027-01-01
approved-by: singhjot85
---
# rules-engine-admin — Analysis

## Goal
Build the component-based Interactive Rule Admin workbench for issue #95 (under parent #35) on top of the merged Django Integration (#94) and Core 1/2 (#92, #93). Ops/admin users can open the workbench from Django Admin (`+ Rule Workbench` button beside `+ Add` on the changelist, plus per-row / change-form links), author multi-state workflows visually without hand-writing JSON, validate against server diagnostics, compare/clone/publish/retire versions, dry-run with schema-driven forms, and step through recorded execution traces in an interactive debugger.

## Context & Reuse
- Builds on `core/libraries/rules_engine/authoring.py` (`RuleAuthoringService`): `list_versions`, `get_version`, `create_draft`, `clone_version`, `update_draft`, `validate_draft`, `publish`, `retire`, `remove`, `list_components`, `dry_run`, `revision_token`.
- Builds on `core/libraries/rules_engine/admin.py` (`RuleEngineRulesAdmin(CoreAdminBase)`), `permissions.py` (codenames + `has_rule_permission`), and `runtime.py` (`check_json_byte_size`, `get_rules_engine_settings`).
- Follows the existing Django Admin custom template/static pattern from `core/libraries/swappable_settings/templates/admin/swappable_settings/constance_change_list.html` and `core/libraries/swappable_settings/admin.py`.
- All views, templates, and static assets stay inside `core/libraries/rules_engine/` (app-namespaced) with zero changes to `core/libraries/rules_engine/core/` or `core/libraries/rules_engine/__init__.py`.
- Visual reference: `local_data/rules_engine/rule-admin-preview.html` (adapted to Django Admin theme tokens and full interactive editing).

## Decisions
- D1: Use Django Admin DTL templates extending `admin/base_site.html` under `core/libraries/rules_engine/templates/admin/rules_engine/`, with modular vanilla ES-module JS and CSS under `core/libraries/rules_engine/static/rules_engine/` (no build step, no CDN, no external JS framework).
- D2: Expose authenticated, CSRF-protected admin JSON endpoints via `RuleEngineRulesAdmin.get_urls()` implemented in `core/libraries/rules_engine/admin_views.py`; every endpoint delegates exclusively to `RuleAuthoringService` and never introduces a second rule interpreter or public DRF API.
- D3: Entry points in Django Admin: (a) a "Rule Workbench" button beside `+ Add` in `change_list.html` (`object-tools-items`) opening the blank/new workbench or catalog, and (b) an "Open in Workbench" link on each changelist row and on the change form (`change_form.html`).
- D4: Render the workflow graph using a zero-dependency inline SVG layout engine in vanilla JS that supports branches, multi-state cycles, self-loops, transition order badges, selection highlight, validation error markers, and debugger visit highlighting.
- D5: All authoring edits maintain canonical DSL structure losslessly: preserve state names, rule/action/transition array order, priorities, literal `null` vs omitted keys, policy overrides, defaults, and unknown extension fields/schema keywords via raw/read-only preservation when not representable visually.
- D6: Candidate validation endpoint runs `RuleEngine.validate_definition()` (via `authoring.py`'s engine) on an unsaved candidate snapshot without mutating DB state, returning RFC 6901 `ValidationIssue` entries mapped back to specific UI tabs, states, rules, actions, transitions, or schema fields.
- D7: No new database models or migrations. Graph layout coordinates, dry-run inputs, and debug traces remain ephemeral client state and are never injected into the executable `rule` JSON DSL.
- D8: Version management exposes semantic-version history (via `list_versions`), structured diff comparison between two versions, draft cloning, explicit confirmation modals for publish and retire, and read-only enforcement for `published`/`retired` rules.
- D9: Multi-agent relay on branch `feature/95-rules-engine-interactive-admin`: Implementer -> Testing & Docstring agent -> Read-only Reviewer agent.

## Concerns
| Concern | Plan |
| --- | --- |
| **Tenancy** | All views run under the active tenant schema via Django Admin middleware; `RuleAuthoringService` and `RuleQuerySet` reject missing or `public` schemas with `RuleTenantContextError` (mapped to HTTP 400/403). No tenant ID is accepted from request payloads. |
| **Data & migrations** | Zero new models and zero migrations. `make db-dump` is not required because no schema or data mutation is introduced by the feature itself. |
| **Failure policy** | `RuleAuthoringService` and `RuleEngineError` subclasses map cleanly to typed JSON error envelopes (`code`, `message`, `path`, `details`, `issues`, optional `trace`/`stats`) with appropriate HTTP status codes (400 validation/input, 403 permission/tenant, 404 not found, 409 stale revision/concurrency, 413 payload limit, 422 invalid definition). No partial `rule_response` is returned on dry-run failure. |
| **Permissions** | Every view uses `self.admin_site.admin_view(...)` plus server-side `authorize_*` checks via `RuleAuthoringService` and `has_rule_permission`. UI hides/disables unauthorized buttons (add/change/evaluate/debug/publish/retire) using server-provided capability flags while keeping backend checks authoritative. |
| **Logging & PII** | Endpoints never log raw payloads, configs, outputs, or full traces. Dry-run traces are never written to `localStorage`/`sessionStorage` or persistent DB tables, and redaction/truncation flags returned by Core are surfaced explicitly. |
| **Compatibility & settings** | Reuses `RULES_ENGINE_SETTINGS` (`MAX_SNAPSHOT_BYTES`, `MAX_DRY_RUN_PAYLOAD_BYTES`). No changes to `core/libraries/rules_engine/core/`, `__init__.py`, `models_abstract.py`, `models.py`, or `services.py`. One minimal addition to `authoring.py` (`validate_candidate`) supports unsaved candidate validation through the same engine and byte-cap checks. |

## Tradeoffs & Alternatives Considered
- Standalone SPA / React / Vite workbench — rejected: adds a build toolchain and diverges from Django Admin auth/CSRF integration.
- Separate public DRF API — rejected: #95 is an admin-only authoring tool and already has `RuleAuthoringService` for server-side logic.
- Third-party graph library (Cytoscape/D3/Mermaid) — rejected: inline SVG needs zero vendored dependencies, works offline/without CDN, and directly supports our cycle/self-loop and keyboard-selection model.
- JSON-only editor with `django_jsonform` — rejected: issue #95 explicitly requires visual workflow, expression, action, schema, evaluator, and debugger components.

## Not doing
- New database models or migrations (no saved regression tests, no persisted graph coordinates, no execution history).
- Maker-checker approval workflow.
- Custom Python/JS code editor or client-side rule interpreter.
- Domain-specific integrations (transit orders, documents, etc.).
- Modifying `core/libraries/rules_engine/core/` or `core/libraries/rules_engine/__init__.py`.
- Public DRF endpoints or standalone ops portal.
