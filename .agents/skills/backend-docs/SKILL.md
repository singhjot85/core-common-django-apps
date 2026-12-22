---
name: backend-docs
description: Use when a change alters documented behavior, when creating a new app or module, or when writing or editing any Readme.md or docs/ file. Defines what documentation exists, where it lives, the Readme template (with ER, FSM, and Flow sections), and how short it must be. Docstrings are handled by backend-doc-string.
---

# Backend documentation

Goal: an agent or developer who reads one Readme understands the module's role and public surface in under two minutes. Short and accurate beats long and complete.

## Where things live

| What | Where | Audience |
| --- | --- | --- |
| Module/app overview & design | `Readme.md` next to the code (from `templates/Readme.template.md`) | humans and agents |
| Function/class contracts | docstrings (use `backend-doc-string`) | developers |
| Feature rationale & decisions | `docs/<slug>/analysis.md` | humans and agents (kept after merge) |
| Feature plan & role handoffs | `docs/<slug>/handoff.md` | agents; kept as permanent record |

Never put human-facing module docs in `docs/`. Never put per-task decision logs in a `Readme.md`.

## Three-document planning flow (Tier M and L)

1. **`docs/<slug>/analysis.md`** (why): created from `backend-feature-lifecycle/templates/analysis-M.md` or `analysis-L.md`. Edit in place; never append chat logs. Kept after merge.
2. **Module `Readme.md` draft** (what): created or updated from `templates/Readme.template.md` with `status: draft`. Includes dedicated **Data Model (ER)**, **State Machine (FSM)**, and **Flows** diagram sections (omit any section that does not apply). After implementation, the finisher/docs role verifies it against the code and sets `status: verified` and `verified-against: <short-sha> <YYYY-MM-DD>`.
3. **`docs/<slug>/handoff.md`** (do): created by the planner for Tier M and L only, from `backend-feature-lifecycle/templates/handoff-M.md` or `handoff-L.md`. It is the shared memory between roles and a permanent record: committed with the PR, never deleted. After merge, only the Retro may change. Tier S has no `analysis.md`, no `handoff.md`, and no Readme draft.

## When to update

- New app, model, setting, manager helper, endpoint, task, or cron: update that module's `Readme.md` in the same change.
- Behavior change or fix that makes the Readme wrong: fix the Readme in the same change.
- Nothing documented changed: do not touch the docs.
- A Readme with only `TODO` is worse than none. Fill it or delete it.

## Style (target 40-100 lines for Readmes)

- No code dumps: never paste whole classes or boilerplate. A snippet only for a non-obvious integration pattern, max ~10 lines.
- Describe behavior, not implementation. If the Readme restates the code line by line, delete the repetition.
- Tables for lists of models, settings, FSM transitions, or endpoints. Prose for the why. Mermaid diagrams (`erDiagram`, `stateDiagram-v2`, `flowchart`) for ER, FSM, and Flows when applicable.
- Link to other Readmes instead of repeating them.
- Remove superseded statements; do not append "update:" notes. History belongs in git.

## Check before finishing

- `python scripts/check_docs.py <module>/Readme.md --phase done` (for templated Readmes, `status` must be `verified`).
- `python scripts/check_docs.py docs/<slug>/analysis.md --handoff docs/<slug>/handoff.md` (for Tier M/L).
- Every statement in the Readme is still true (names, endpoints, settings keys exist).
- No `TODO` stubs left behind.
- No duplicated content between Readme and docstrings.
