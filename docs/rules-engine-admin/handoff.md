---
slug: rules-engine-admin
tier: L
status: testing
date: 2027-01-01
analysis: docs/rules-engine-admin/analysis.md
readme: core/libraries/rules_engine/Readme.md
---
# rules-engine-admin

## Constraints
- Implement issue #95 (Interactive Rule Admin) under parent #35 on branch `feature/95-rules-engine-interactive-admin` off `main` (`f7f45bc`).
- Entry points: button beside `+ Add` on the Django Admin changelist screen AND per-row / change-form link opening the workbench page.
- Visual reference: `local_data/rules_engine/rule-admin-preview.html` (adapted to Django Admin theme, full interactive editing).
- Keep `core/libraries/rules_engine/core/` and `core/libraries/rules_engine/__init__.py` untouched and Django-free.
- Do not add new DB models, migrations, CDN dependencies, build steps, or a second rule interpreter.
- Multi-agent orchestration: Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent.
- Small single-purpose functions; full type annotations with `TYPE_CHECKING`; Google-style docstrings.
- Never push unless explicitly asked.

## Goal
Deliver the component-based Interactive Rule Admin workbench inside Django Admin for `core.libraries.rules_engine`: catalog/version management (search, clone, compare, publish, retire), visual SVG workflow builder (states, cycles, self-loops, atomic rules, priorities, transitions, policies), guided expression & registry-driven action builders, schema/config/defaults editors with lossless canonical DSL round-trip, server-validated diagnostics mapping, schema-driven dry-run evaluator, and interactive trace debugger.

## Decisions
- D1: Django Admin DTL templates extending `admin/base_site.html` + vanilla ES-module JS/CSS (no build step, no CDN).
- D2: Scoped authenticated CSRF-protected URLs via `RuleEngineRulesAdmin.get_urls()` in `admin_views.py` delegating to `RuleAuthoringService`.
- D3: Changelist button beside `+ Add` plus per-row and change-form "Open in Workbench" links.
- D4: Zero-dependency inline SVG workflow graph renderer supporting branches, cycles, self-loops, order labels, error markers, and debug highlighting.
- D5: Lossless canonical DSL serialization/hydration preserving order, `null` vs omitted keys, defaults, policies, and unknown extensions.
- D6: Add `RuleAuthoringService.validate_candidate()` for unsaved candidate validation without DB writes.
- D7: Zero new models/migrations; layout coordinates, dry-run inputs, and traces stay ephemeral client state.
- D8: Version compare (structured diff), clone, confirm-publish, confirm-retire, and read-only published/retired UX.
- D9: Relay: Implementer -> Testing & Docstring Agent -> Read-only Reviewer Agent.

## Design
- `core/libraries/rules_engine/Readme.md#interactive-rule-admin-ui`
- `core/libraries/rules_engine/Readme.md#flows`
- `core/libraries/rules_engine/Readme.md#public-interface`
- `core/libraries/rules_engine/Readme.md#permissions`
- `core/libraries/rules_engine/Readme.md#gotchas`

## Reuse
- `core/libraries/rules_engine/authoring.py` (`RuleAuthoringService`)
- `core/libraries/rules_engine/admin.py` (`RuleEngineRulesAdmin(CoreAdminBase)`)
- `core/libraries/rules_engine/permissions.py` (`has_rule_permission`, codenames)
- `core/libraries/rules_engine/runtime.py` (`check_json_byte_size`, `get_rules_engine_settings`)
- `core/libraries/swappable_settings/templates/admin/swappable_settings/constance_change_list.html` (Django Admin template extension pattern)

## Change list
| Section | File | Purpose |
| --- | --- | --- |
| A | `core/libraries/rules_engine/authoring.py` | Add `validate_candidate()` for unsaved candidate validation via `self._engine.validate_definition()` |
| A | `core/libraries/rules_engine/admin_views.py` (new) | Authenticated, CSRF-protected admin page & JSON adapter views wrapping `RuleAuthoringService` |
| A | `core/libraries/rules_engine/admin.py` | Wire `get_urls()`, changelist/change-form templates, per-row "Workbench" link, and capabilities context |
| B | `core/libraries/rules_engine/templates/admin/rules_engine/change_list.html` (new) | Extends `admin/change_list.html` to add "Rule Workbench" button beside `+ Add` |
| B | `core/libraries/rules_engine/templates/admin/rules_engine/change_form.html` (new) | Extends `admin/change_form.html` to add "Open in Workbench" button on object tools |
| B | `core/libraries/rules_engine/templates/admin/rules_engine/workbench.html` (new) | Main workbench shell (top bar, catalog drawer, Builder/Evaluator/Debugger/Versions tabs, modals) |
| B | `core/libraries/rules_engine/static/rules_engine/css/workbench.css` (new) | Django Admin dark/light-compatible workbench layout and component styles |
| C | `core/libraries/rules_engine/static/rules_engine/js/api.js` (new) | CSRF-safe fetch client with typed error handling and double-submit guards |
| C | `core/libraries/rules_engine/static/rules_engine/js/state.js` (new) | Canonical DSL hydration/serialization (lossless), dirty tracking, revision token, issue lookup |
| C | `core/libraries/rules_engine/static/rules_engine/js/workflow_graph.js` (new) | Zero-dependency inline SVG graph renderer (branches, cycles, self-loops, order badges, highlights) |
| C | `core/libraries/rules_engine/static/rules_engine/js/expressions.js` (new) | Guided condition/value expression builder (AND/OR/NOT, ops, functions, path picker, lossless fallback) |
| C | `core/libraries/rules_engine/static/rules_engine/js/actions.js` (new) | Registry-driven action & policy builder (literal vs expression toggle, target picker, parameter forms) |
| C | `core/libraries/rules_engine/static/rules_engine/js/schemas.js` (new) | Structured input/output schema builder, config key/value editor, defaults editor, lossless unknown-keyword preservation |
| C | `core/libraries/rules_engine/static/rules_engine/js/evaluator.js` (new) | Schema-driven dynamic input form, dry-run execution, structured output & typed error rendering |
| C | `core/libraries/rules_engine/static/rules_engine/js/debugger.js` (new) | Interactive recorded-trace replay (timeline, step controls, graph highlight, events, mutation diffs, truncation banner) |
| C | `core/libraries/rules_engine/static/rules_engine/js/versions.js` (new) | Catalog search/list, clone, structured version diff compare, confirm publish/retire dialogs |
| C | `core/libraries/rules_engine/static/rules_engine/js/workbench.js` (new) | Main ES-module controller orchestrating tabs, state, validation issue focusing, modals, and keyboard shortcuts |
| D | `core/libraries/rules_engine/tests/admin_ui/` (new) | Django admin view, transport, CSRF, auth/permission, tenant isolation, round-trip, dry-run/trace, and fixture tests |
| E | `core/libraries/rules_engine/Readme.md` | Verified against code (`status: verified`) |

## E2E flows
- Admin entry & catalog: changelist renders "Rule Workbench" button; workbench HTML loads with capability flags; catalog search/list returns numeric-sorted versions scoped to active tenant.
- Author, validate, save, publish: create draft -> update draft with revision token -> validate candidate (invalid highlights issue path, valid passes) -> publish -> verify published row is read-only.
- Dry-run & trace debug: evaluate saved rule or unsaved candidate with Parent Reference Fixture -> verify output, counters, and bounded trace; evaluate invalid input -> verify typed error with no `rule_response`.
- Version clone, compare & retire: clone published rule to new draft -> fetch versions for diff -> retire published rule with revision check.
- Security & tenant isolation: cross-tenant rule ID returns 404; unauthorized user denied per action (`add`, `change`, `evaluate_rule`, `debug_rule`, `publish_rule`, `retire_rule`); stale revision returns 409; public schema rejected; CSRF enforced on mutating POSTs.

## Roles
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections A–C | strong |
| testing-docstring | Change list sections D–E plus docstring/annotation audit across all new/changed Python files | mid |
| reviewer | Read-only review against this file, `Readme.md`, `backend-code-style`, and gates | strong |

## Risks and compatibility
- Keep `core/libraries/rules_engine/core/` and `core/libraries/rules_engine/__init__.py` untouched; pure-Python tests (`-p no:django`) must remain green.
- No DOM XSS: all user/rule strings rendered via `textContent` or strict escaping; never `innerHTML` untrusted data.
- `RuleAuthoringService.dry_run()` fails with `RuleEngineError` on runtime/input errors; admin adapter must return safe error JSON (no partial `rule_response`, no trace leakage when `debug_rule` is absent).

## Definition of done
- [x] Sections A–C implemented with `core/libraries/rules_engine/__init__.py` and `core/` untouched
- [x] Changelist "Rule Workbench" button beside `+ Add` and per-row/change-form "Open in Workbench" links wired
- [x] All admin endpoints enforce `admin_view`, CSRF, tenant scope, byte limits, revision checks, and `authorize_*` permissions
- [ ] `core/libraries/rules_engine/tests/admin_ui/` passes (`make t TEST_DIR=core/libraries/rules_engine/tests/admin_ui`)
- [x] Existing Django tests pass (`make t TEST_DIR=core/libraries/rules_engine/tests/django`) and Core pure-Python tests pass (`-p no:django`)
- [x] Every new/changed Python function and class has Google-style docstrings and full type annotations
- [ ] `core/libraries/rules_engine/Readme.md` verified against code (`status: verified`)
- [ ] Read-only reviewer reports zero must-fix findings in `docs/rules-engine-admin/handoff.md`
- [ ] `poetry run pre-commit run --files ...` clean on all changed files
- [ ] `docs/rules-engine-admin/handoff.md` passes `check_handoff.py --phase done` and `Readme.md` passes `check_docs.py --phase done`

## Not doing
- New DB models or migrations, maker-checker approval, saved regression tests, persisted graph coordinates, persistent execution trace history, public DRF endpoints, third-party CDN libraries, domain-specific integrations.

## Handoff notes
<!-- implementer -> testing-docstring: -->
- Added `RuleAuthoringService.validate_candidate()` (no DB writes, checks `authorize_change` and `MAX_SNAPSHOT_BYTES`).
- Added `admin_views.py` with 13 views (workbench shell + metadata + catalog + detail + create + clone + save + validate + validate-candidate + publish + retire + dry-run + dry-run-candidate), strict JSON parsing (`parse_constant`), byte caps, `csrf_protect`, tenant check, and safe error envelopes (strips `rule_response` always, strips `trace`/`trace_truncated` when `debug_rule` is absent).
- Wired `RuleEngineRulesAdmin.get_urls()` wrapping all views in `admin_site.admin_view`, changelist/change-form templates, per-row `workbench_link`, and `extra_context`.
- Added DTL templates (`change_list.html`, `change_form.html`, `workbench.html`), Django-Admin-theme `workbench.css`, and 10 vanilla ES modules under `static/rules_engine/js/` using DOM helpers/`textContent` (no `innerHTML` with untrusted data, no CDN, no build step).
- Verified existing tests pass: `core` pure-Python (`359 passed`) and `django` (`54 passed`); `core/` and `__init__.py` untouched. Please add `tests/admin_ui/` covering all E2E flows, CSRF, permissions, tenant isolation, validation, dry-run error/trace redaction, and fixture round-trips, audit docstrings/annotations, and verify `Readme.md`.
<!-- tester -> docs / reviewer: -->
- Added `core/libraries/rules_engine/tests/admin_ui/` (`conftest.py`, `test_entry_and_catalog.py`, `test_authoring_lifecycle.py`, `test_dry_run_and_security.py`) using `RuleEngineRulesFactory` and real tenant schemas (`3 passed, 22 xfailed` strict).
- **Production bug (needs rework)**: `RuleEngineRulesAdmin` uses `@admin.register(RuleModel)` (default `admin.site`) instead of `site=private_admin_site` (mounted at `/admin/` in `core/config/urls/urls.py`). `admin.py` (`_workbench_url`), `admin_views.py` (`_url_name`), and `workbench.html` (`{% url 'admin:...' %}`) also hardcode the `'admin:'` namespace instead of using `admin_site.name` (`private_admin`). All 22 HTTP endpoint tests are marked `xfail(strict=True)` pending this fix; `admin_ui/conftest.py`'s `admin_url()` must switch to `private_admin:` once fixed.
- Docstring & annotation audit clean across `authoring.py`, `admin_views.py`, and `admin.py`; no production files edited.
- `Readme.md` left at `status: draft` (not marked `verified`) because the admin routes are unreachable on `/admin/` until `private_admin_site` registration and namespace fix land. Also note `workbench.html` passes config via `json_script:"re-workbench-config"` (not `data-*` attributes).
- Suites green: `django` (`54 passed`), `core` pure-Python (`359 passed`), `admin_ui` (`3 passed, 22 xfailed`).
<!-- reviewer -> orchestrator: -->

## Retro
