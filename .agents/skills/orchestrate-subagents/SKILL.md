---
name: orchestrate-subagents
description: Load for tier M and L tasks (triage is in backend-feature-lifecycle), never for tier S. Runs a task as a relay of fresh-context roles on one branch, one writer at a time - implementer then finisher (M); implementer, tester, docs, reviewer (L) - with docs/<slug>/handoff.md, docs/<slug>/analysis.md, and module Readmes as shared memory. Harness-agnostic - works with sub-agent spawning, manual fresh sessions, or small-context local models.
---

# Orchestrating a relay of roles

One agent doing everything decays: it loads the rules early, then rushes the end. In a relay each role starts fresh, loads only its own skills, reads one short file, does one job and leaves evidence. Quality comes from the structure, not from any one model, so the same setup works with strong, cheap and local models.

## Principles

1. **Roles, not slices.** Roles run in sequence. Exactly one writes at a time, on one branch, in one working tree. No worktrees, so a human can review while the work happens.
2. **The planning documents are the only shared memory:** `docs/<slug>/handoff.md` (what to do), the module Readme draft (the approved design), and `docs/<slug>/analysis.md` (why). Never forward the chat.
3. **A role's context is the handoff, the Readme sections it points to, the files its Change list names, and `git diff`.** Read `analysis.md` only where the handoff cites a decision ID. No repo-wide re-scan; use `graphify query` for a specific lookup.
4. **Read-only work may run in parallel** (exploration, review). Writers never do.
5. **The orchestrator plans, briefs, verifies and closes.** It writes no feature code. A few lines of glue are fine; anything larger goes back to the role.
6. **Never push unless explicitly asked.** One commit per phase; within a Tier M/L relay, a role may create one or more commits matching its phase/working-slice boundaries (never split by file category such as "all CSS"). The user's constraints are copied into the handoff and every brief.
7. **In a host repo, no role edits the core submodule.** Core needs go through `core-boundary`.

## The relay

- **M:** orchestrator (plans) -> implementer -> finisher.
- **L:** orchestrator (plans) -> implementer (one session per Change list section when the work is big) -> tester -> docs -> reviewer.

Findings from any role or gate go back to the role that owns the code, as a rework brief.

The orchestrator's plan is three documents, written only after every decision is settled with the user: `analysis.md`, the Readme draft, then `handoff.md` (see `backend-docs` and `backend-feature-lifecycle`). If the task touches templates, CSS, JS, or UI labels, the orchestrator loads `backend-ui-templates` during planning to trace UI choices through the backend and enforce the API boundary.

## Role cards

**Implementer**
- Loads: `vcs-workflow`, `graphify`, `backend-code-style`; `backend-ui-templates` if the Change list includes templates, CSS, JS, labels, or static assets; `create-django-app` or `add-seeder` if the Change list needs them.
- Does: implements the Change list, building to the Readme design the handoff points to (ER, FSM, flows, interface); writes docstrings (`backend-doc-string` convention) and full annotations as it writes each function; runs the app's existing tests; records UI review-guide notes in `Handoff notes` when UI files are changed. If the design cannot be built as written, it stops with `needs-decision`.
- Must not: write new tests, edit Readmes, change the plan or diverge from the Readme design, touch files outside the Change list, or change Python contracts during UI work.
- Exit: Change list done, existing tests pass, committed per phase/working-slice.
- Model hint: strong or mid.

**Finisher (M)**
- Loads: `backend-pytest`, `backend-doc-string`, `backend-docs`; `backend-e2e-test` if the Definition of done lists flows; `backend-ui-templates` if UI files are in the Change list (for UI testing rules: test API contracts + optional render smoke test, no HTML/layout assertions).
- Does: writes the tests the Definition of done lists, including one test per FSM transition row (valid and invalid) and one per Readme flow, and proves each can fail; audits the diff for docstrings and annotations and fixes gaps; verifies the Readme against the code (see Readme verification below); runs the gates; ticks each item with evidence.
- Must not: change production behaviour. A test that exposes a production bug becomes `xfail(strict=True)` plus a handoff note and status `needs-rework`.
- Exit: every item ticked with evidence, gates pass, committed.
- Model hint: mid or cheap.

**Tester (L)**
- Loads: `backend-pytest`, `backend-e2e-test`; `backend-ui-templates` if UI files are in the Change list (no HTML/layout assertions; test API contracts + optional render smoke test).
- Does: unit tests, one test per FSM transition row (valid and invalid), and one E2E flow per Readme flow including tenant isolation; proves each test can fail.
- Must not: change production behaviour (same `xfail` rule as the finisher).
- Model hint: mid.

**Docs (L)**
- Loads: `backend-doc-string`, `backend-docs`.
- Does: fills docstring and annotation gaps the gate reports on the diff; verifies each Readme against the code (see Readme verification below).
- Must not: change behaviour or tests.
- Model hint: cheap.

**Reviewer (L, read-only)**
- Loads: `backend-code-style`; also `backend-ui-templates` if UI files appear in the diff.
- Does: compares the diff to the Change list, the Readme design (ER, FSM, flows) and the Definition of done; applies the reviewer checklist in `backend-code-style` (and `backend-ui-templates` if applicable); runs the gates; reports findings as must-fix or should-fix.
- Must not: edit any file.
- Model hint: strong.

**Readme verification** (finisher at M, docs role at L). The Readme draft is the approved design. Compare its ER, FSM, flows, interface and settings with the code.
- They match: set `status: verified` and `verified-against: <short sha> <YYYY-MM-DD>`, and add real gotchas discovered while building.
- They differ: do **not** edit the Readme to match the code. Record the difference under Handoff notes and report `needs-rework` (the code is wrong) or `needs-decision` (the design should change). If the user approves a change, the orchestrator amends `analysis.md` and the Readme together.

Model hints are advice. Use what your harness offers. The gates and the reviewer compensate for a weaker model; do not compensate by lengthening the briefs.

## The brief (the same shape for every role)

```
You are the <ROLE> for <slug>.
1. Load these skills: <list from the role card>.
2. Read docs/<slug>/handoff.md, the Readme sections it points to, and only the files its Change list names. Read analysis.md only where the handoff cites a decision ID. Do not scan the repo.
3. Do only your role. Anything outside it: stop and say so in your report.
4. Obey the Constraints section of the handoff.
5. Tick your Definition of done items with evidence. Add at most 5 bullets under Handoff notes.
6. Commit on the current branch as "<type>(<scope>): <summary>". Do not push.
7. Reply in exactly this format (max 20 lines):
   STATUS: done | blocked | needs-decision | needs-rework
   COMMIT:
   FILES CHANGED:
   OUT-OF-SCOPE TOUCHED: none | list
   COMMANDS RUN AND RESULTS:
   NOT VERIFIED:
   QUESTIONS:
<role card text: Does / Must not / Exit>
```

For a rework brief, add the findings verbatim and name the files they concern.

## Orchestrator checklist

**Before the relay**
- Working tree clean (`git status`); on the task branch.
- `analysis.md` is approved, the Readme draft is in place, the handoff and both documents pass `check_handoff.py` and `check_docs.py`, and the user approved the plan (L: and the cost). The three documents are committed together as `docs(<scope>): plan`.
- If anything migrates or mutates data: one backup now (`make db-dump`), filename in the handoff.

**After each role (do not trust the summary)**
- `git diff --stat` against the Change list. A path outside it: reject.
- Run the gates (`scripts/quality_gate.sh`) and read the handoff ticks and their evidence.
- Wrong or incomplete: rework brief to the same role. After two rework rounds, stop and tell the user.
- `needs-decision`: batch the questions to the user, each with a recommendation. Roles cannot ask the user anything themselves.

**Closing**
- Final gates on the finished branch: `scripts/quality_gate.sh` with `PHASE=done`, `make t`, `poetry run pre-commit run --all-files`, `graphify update .`.
- Set `status: done`, fill the **Retro** (max 8 lines: rework rounds, what a gate caught that a role skipped, which instruction was ignored, what to change in the setup).
- `python scripts/check_handoff.py docs/<slug>/handoff.md --phase done` and `python scripts/check_docs.py <module>/Readme.md --phase done` (the Readme must be `verified`).
- Report to the user. The handoff stays in the repo as the record.

## Without sub-agent spawning (manual relay, local models)

- The relay is the same. Start a fresh session per role, paste the brief, let the handoff and git carry the state. The `status:` field and the ticked checklist show where to resume.
- **Small context windows:** the planner keeps each Change list section to about one module. One session takes one section. If a role's context cannot hold the handoff plus its listed files, split the role (more sessions), not the task.
- **Weaker models follow short instructions best:** use the role card as the prompt, load only the listed skills, and rely on the gates, not on promises.

## Anti-patterns

- The orchestrator writes the feature "because it is faster".
- A brief that forwards the chat or says "implement the billing map".
- Accepting "done" without reading the diff and the evidence.
- Two writers at once, or a role editing files its brief did not list.
- A role making a design decision the plan did not cover.
- A handoff that grows into an essay: facts and paths only.
- Editing the Readme to match the code instead of reporting the difference.
- Writing the planning documents before the decisions are settled.
