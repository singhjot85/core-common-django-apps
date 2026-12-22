---
slug: agent-setup-v2
tier: L
status: planning
date: 2026-12-22
---
# Agent Setup v2 — Analysis & Skill Flow

## 1. Goal

Upgrade the repository's agent workflow, quality gates, and UI template skills so that:
- Tasks are sized (S / M / L) and M/L tasks run as a sequential, single-writer relay (`orchestrate-subagents`) with `analysis.md`, module `Readme.md`, and `handoff.md` as shared memory.
- Code shape, docstrings (`backend-doc-string` convention), and type annotations are enforced on changed files via `ruff.gate.toml` + `scripts/quality_gate.sh` + `diff-cover`.
- Server-rendered Jinja2 UI work follows `backend-ui-templates` cleanly within both Tier S and the Tier M/L relay.
- Core-only skills are excluded from host symlinking via `.no-link`.
- `ponytail` is completely excluded.

---

## 2. Settled Decisions

| ID | Decision |
| --- | --- |
| D1 | **`vcs-workflow` push rule:** Default is **do not push unless explicitly asked** in the current request. Permission to commit is never permission to push (no indirect interpretation). |
| D2 | **Commit unit & role commits (quoted rephrase):** *"One commit per phase; within a Tier M/L relay, a role may create one or more commits matching its phase/working-slice boundaries (never split by file category such as 'all CSS')."* |
| D3 | **Ruff & legacy backlog:** Add `ruff ==0.9.10` to `[project.optional-dependencies].dev` in `pyproject.toml` (matching `.pre-commit-config.yaml`). Keep strict shape/typing/docstring rules (`C901`, `PLR0911–0915`, `D100–D103`, `ANN`, `TC`) in a separate `ruff.gate.toml` for changed files only (see [ruff-backlog-report.md](./ruff-backlog-report.md): 1,389 repo-wide violations across 252/465 files). |
| D4 | **`.no-link` marker:** Implement `.no-link` skipping in `scripts/link_agents.sh` and `scripts/list_agents.sh`, and add `.agents/skills/resolve-core-issue/.no-link`. |
| D5 | **UI skill (`backend-ui-templates`) confirmations:** Resolve all `[CONFIRM]` markers: (a) preserve `common.css` / `mobile.css` (`max-width: 1023px`) / `desktop.css` (`min-width: 1024px`) + Django Admin exception; (b) require all languages configured in `SUPPORTED_LANGUAGES` / the feature label JSON (not hardcoded English+Hindi); (c) `data-*` attributes only for template-to-JS handoff; (d) note Google Fonts in `auth_view.jinja` as a current CDN exception; (e) no headless screenshots, optional render smoke test. |
| D6 | **Docstring convention:** Align all code-style examples and gate rules (`D100–D103`) with `backend-doc-string` (opening/closing `"""` on their own lines, module docstrings required). |
| D7 | **Docs cleanup:** Clean up stale claims in `core/templates/Readme.md` (and add the `<20`-line label resolution summary) in a dedicated commit/phase. |
| D8 | **`diff-cover` & `coverage.xml`:** Add `diff-cover` to dev dependencies and store `coverage.xml` inside a `.gitignored` and `.dockerignored` directory (e.g. `reports/`). |
| D9 | **`analysis.md` + Readme design:** Keep `docs/<slug>/analysis.md` alongside `handoff.md` and module `Readme.md` (with dedicated FSM, ER, and Flow Diagram sections, omitted when not needed). |

---

## 3. UI Skill (`backend-ui-templates`) Integration in the Orchestration Flow

### Gap identified in the draft prompts
- `SKILL-backend-feature-lifecycle (1).md` routes UI work to `backend-ui-templates` in its routing table and forbids side-effect backend edits.
- However, `SKILL-orchestrate-subagents (1).md` did **not** include `backend-ui-templates` on the **Implementer**, **Tester/Finisher**, or **Reviewer** role cards, and `SKILL-backend-ui-templates.md` pre-dated v2 (assuming a single-agent flow with no `handoff.md` or relay).

### How it fits into v2
- **Tier S (single agent):** `backend-feature-lifecycle` loads `backend-ui-templates` directly when templates, CSS, JS, labels, or static assets are touched.
- **Tier M / L (relay via `orchestrate-subagents`):**
  1. **Planner (Orchestrator):** Loads `backend-ui-templates` during planning if UI is in scope — traces every UI action -> API call -> saved state, enforces the API boundary (any backend gap becomes its own planned item/task), and reads `core/templates/Readme.md`.
  2. **Implementer:** Loads `backend-ui-templates` whenever the `Change list` includes templates, CSS, JS, labels, or static assets, and records review-guide notes (URLs, states, widths, interactions) in `Handoff notes`.
  3. **Finisher (M) / Tester (L):** Follows `backend-ui-templates` Testing rules when UI is in scope (no HTML/layout assertions; test API contracts + optional render smoke test).
  4. **Reviewer (L):** Applies `backend-ui-templates` Checklist alongside `backend-code-style` when UI files appear in the diff.

### Skill Invocation Flowchart

```mermaid
flowchart TD
    Start["Session Start: Load vcs-workflow + graphify"] --> Triage{"Bug or Feature?"}
    Triage -->|"Bug inside existing interfaces"| Bugfix["backend-bugfix"]
    Triage -->|"New feature / model / task / refactor / UI"| Lifecycle["backend-feature-lifecycle: Step 0 Size"]

    Bugfix -->|"Trips M/L signal"| Lifecycle
    Bugfix -->|"Stays Tier S"| TierS

    Lifecycle -->|"Tier S (<=3 files, 1 app)"| TierS["Single Agent Flow"]
    TierS --> S_Code["Load backend-code-style (if Python) / backend-ui-templates (if UI)"]
    S_Code --> S_Test["Load backend-pytest"]
    S_Test --> S_Docs["Load backend-doc-string + backend-docs (if needed)"]
    S_Docs --> Close["Closing Check + quality_gate.sh + pre-commit"]

    Lifecycle -->|"Tier M or L"| Plan["Orchestrator: Orient + Decide with User"]
    Plan -->|"UI in scope"| PlanUI["Load backend-ui-templates (trace UI->API, boundary check)"]
    Plan -->|"New app / seeders"| PlanScaffold["Note create-django-app / add-seeder in Change list"]
    Plan --> DocsWrite["Load backend-docs: write analysis.md + Readme draft + handoff.md"]
    PlanUI --> DocsWrite
    PlanScaffold --> DocsWrite
    DocsWrite --> LintPlan["check_docs.py + check_handoff.py -> User Approval"]
    LintPlan --> Relay["Load orchestrate-subagents (1 writer at a time, same branch)"]

    Relay --> Impl["Implementer: vcs-workflow, graphify, backend-code-style (+ backend-ui-templates / create-django-app / add-seeder if in Change list)"]
    Impl -->|"Tier M"| Finisher["Finisher (M): backend-pytest, backend-doc-string, backend-docs (+ backend-e2e-test if flows)"]
    Impl -->|"Tier L"| Tester["Tester (L): backend-pytest + backend-e2e-test"]
    Tester --> DocsRole["Docs (L): backend-doc-string + backend-docs (verify Readme)"]
    DocsRole --> Reviewer["Reviewer (L, read-only): backend-code-style (+ backend-ui-templates if UI diff)"]
    Finisher --> FinalGate["Orchestrator Closing: PHASE=done quality_gate.sh, make t, diff-cover, pre-commit, Retro"]
    Reviewer --> FinalGate
```

---

## 4. Known Gaps Identified

1. **Missing `Readme.template.md`, `analysis-M.md`, `analysis-L.md`, and `scripts/check_docs.py`:**
   - The `updated/` prompt files reference `backend-docs/templates/Readme.template.md` (with `kind:` front matter and dedicated ER, FSM, and Flow Diagram sections), `backend-feature-lifecycle/templates/analysis-M.md` / `analysis-L.md`, and `scripts/check_docs.py`.
   - None of these 4 files exist in `core-apps-django` or in the `updated/` directory yet. Current `backend-docs/SKILL.md` only has prose guidelines (no definite `Readme.template.md`).
   - **Action:** Either author these 4 files cleanly during implementation (recommended, keeping `Readme.template.md` with `kind:`, `status:`, `verified-against:`, and optional ER/FSM/Flow sections) or supply existing drafts if you have them.
2. **`core/templates/Readme.md` doc drift:**
   - Currently documents `core.js`, `base.jinja`, `base.css`, `components.css`, and `core/forms/*` which do not exist in `core/static/core/` or `core/templates/core/`, while omitting `core/utils/views/labels.py` and `template_label_interface_type`.
3. **Hardcoded English fallbacks in existing auth UI:**
   - `core/templates/core/views/auth_view.jinja` (lines 78, 81) and `core/static/core/js/views/auth_view.js` (lines 69–70) still have hardcoded English default strings; `users_template_label.json` lacks `hi` even though `DEFAULT_SUPPORTED_LANGUAGES` includes `hi`. (Out of scope for this setup task; tracked as known gaps.)

---

## 5. Phased Implementation Plan (1 Commit per Phase)

1. **Phase 1 — Tooling & Quality Gates:** Update `pyproject.toml` (`ruff ==0.9.10`, `diff-cover`), `.gitignore` / `.dockerignore` (`reports/`), `scripts/common.mk` (`quality`, `cov-xml` / `diff-cover`), add `ruff.gate.toml`, `scripts/check_handoff.py`, `scripts/quality_gate.sh` (and `scripts/check_docs.py` if authored).
2. **Phase 2 — `.no-link` Support:** Update `scripts/link_agents.sh` & `scripts/list_agents.sh`; add `.agents/skills/resolve-core-issue/.no-link`.
3. **Phase 3 — New Skills:** Add `backend-code-style`, `orchestrate-subagents` (with UI-skill role routing & quoted commit rule), and `backend-ui-templates` (finalized with confirmed decisions, no `[CONFIRM]` markers).
4. **Phase 4 — Upgrade Existing Skills & Templates:** Update `backend-feature-lifecycle` (+ `handoff-M.md`, `handoff-L.md`, `analysis-M.md`, `analysis-L.md`), `backend-bugfix`, `backend-docs` (+ `Readme.template.md`), and `vcs-workflow` (no auto-push, literal scope, clean-tree start, staged completeness, role/slice commits).
5. **Phase 5 — Top-Level Docs & `core/templates/Readme.md` Cleanup:** Update `AGENTS.md`, `docs/Readme.md`, and clean up `core/templates/Readme.md` (add label resolution summary + fix stale file claims).
6. **Phase 6 — Verification:** Run `check_handoff.py`, `quality_gate.sh`, `poetry run pre-commit run --all-files`, and prepare PR with host-adoption notes.
