---
name: backend-feature-lifecycle
description: Use for any new feature, new or changed model/task/cron/setting, behaviour change or refactor (bug fixes use backend-bugfix, which shares the tiers below). Sizes the task S/M/L; for M and L settles every decision with the user, then writes three documents (analysis, Readme draft, handoff). Implements with a DB backup before execution and routes to the other skills at the step that needs them. Tier M and L run as a relay of roles via orchestrate-subagents.
---

# Backend feature lifecycle

Already loaded at session start: `vcs-workflow`, `graphify`. Load `backend-code-style` for any Python code change (and `backend-ui-templates` for any UI/template/CSS/JS/label change). Precedence: AGENTS.md rules > this skill.

## Step 0: Size the task

State the tier in your first reply, with the signals that decided it.

| Tier | Signals | Run as | Plan lives in |
| --- | --- | --- | --- |
| **S** | at most ~3 files, one app, no new model, migration, endpoint, task or setting, no public interface change | one agent | 3-4 lines in chat |
| **M** | one app with a new model, endpoint, task or setting; or a small new app; up to ~10 files | implementer, then finisher | `analysis.md`, Readme draft and `handoff.md`, from the M templates |
| **L** | more than one app; major refactor; end-to-end feature; public interface change; needs e2e flows; ~10+ files | implementer(s), tester, docs, reviewer | the same three documents, from the L templates |

- Between two tiers: money, auth, tenancy or migrations go up; anything else goes down.
- **L needs the user's approval before the relay starts** (it costs the most).
- Re-size when a signal appears mid-task. Stop, change `tier:` in the handoff, tell the user.
- Tier S gets no analysis, no handoff and no Readme draft. If a documented behaviour changed, fix only the affected Readme lines.

## Tier S: plan in chat

1. Plan in chat: what changes, which files, which test, what could break.
2. Implement (`backend-code-style` for Python, `backend-ui-templates` for UI).
3. Tests (`backend-pytest`): a regression test for a bug, unit tests for new behaviour.
4. Closing check (below).

## Tier M and L: decide first, then write three documents

1. **Orient:** `graphify` for existing models, tasks, crons and patterns (never decide "existing vs new" from memory); read the Readme of every module you will touch; check the branch per `vcs-workflow`. If UI is in scope, load `backend-ui-templates` Step 0.
2. **Decide with the user.** Ask only the real decisions, each with your recommendation, until nothing is open. Do not write the documents yet: they record decisions that are already made.
3. **Write three documents, in this order.** Load `backend-docs`; it says what each one owns. Use only what applies and delete the rest (no "N/A"):
   1. `docs/<slug>/analysis.md` (why): `templates/analysis-M.md` or `analysis-L.md`. Its concern table covers tenancy, data and migrations, async and retries, failure policy, permissions, logging and PII, compatibility, settings.
   2. The module Readme draft (what: ER, FSM, flows, interface, settings): `backend-docs/templates/Readme.template.md`, with `status: draft`. Convert a legacy Readme to the template here. New libraries, apps and services get one.
   3. `docs/<slug>/handoff.md` (do): `templates/handoff-M.md` or `handoff-L.md`, derived from the two above.
4. **Lint** until silent: `python scripts/check_docs.py docs/<slug>/analysis.md --handoff docs/<slug>/handoff.md`, `python scripts/check_docs.py <module>/Readme.md`, `python scripts/check_handoff.py docs/<slug>/handoff.md`. Add `--render` to check the diagrams when `mmdc` is installed.
5. **Present for review** the analysis Decisions table and the Readme diagrams (what the user reads); the handoff is for the agents. Wait for approval, then set analysis `status: approved` and `approved-by`.
6. **Commit** the three documents as one `docs(<scope>): plan` commit, then run the relay with `orchestrate-subagents`. If you cannot spawn agents, it describes the manual version.

## Implementation rules (whoever writes the code)

1. **Backup:** if the plan migrates or mutates data, run `make db-dump` first and note the filename in the handoff.
2. New app: load `create-django-app`. Do not scaffold by hand. Fixtures or seed data: load `add-seeder`.
3. Build to the Readme design (ER, FSM, flows, interface). If it cannot be built as written, stop and ask; never diverge silently.
4. Shape and types per `backend-code-style`; docstrings per `backend-doc-string`.
5. Fail fast: validate at the top, raise early. No unnecessary fallbacks (AGENTS.md rule 7). Cheap paths first. No N+1 (`select_related`/`prefetch_related`, `bulk_create`/`bulk_update`).
6. Side effects only through `queue_task()` (AGENTS.md rule 2).
7. Migrations: `make mm APP_LABEL=<app>`, then `make m` and `make ms`. A stale migration or test DB means stop and report (AGENTS.md rule 10).
8. A UI task whose work needs a backend change: that is its own approved plan, not a side effect.

## Refactors

Behaviour must not change. Run the tests before and after (add tests first if there are none). For anything larger than one function, load `backend-e2e-test` and follow its refactor gate. Find every caller of shared code (`graphify path`/`explain`, then grep) and fix root causes once. Keep public interfaces stable unless the plan says otherwise.

## Closing check (every tier, the last thing before "done")

Agents rush the end of long tasks. Do not answer this from memory: re-read the list against the diff.

- **M and L:** open `handoff.md` and tick each Definition of done item with `evidence:` (a path or a command result). The Readme must be `verified` (see `backend-docs`). Run `PHASE=done scripts/quality_gate.sh` (which runs `check_handoff.py --phase done` and `check_docs.py --phase done`).
- **S:** answer these four from the diff: tests added and run (`backend-pytest`)? docstrings and annotations on every new or changed function (`backend-doc-string`)? Readme still true (`backend-docs`)? `scripts/quality_gate.sh` and `poetry run pre-commit run --all-files` clean?
- Run `graphify update .`.
- Say what you did not verify.

## Skill routing

| Step | Skill |
| --- | --- |
| Any Python code change | `backend-code-style` |
| New app | `create-django-app` |
| Fixtures or dev seed data | `add-seeder` |
| Docstrings | `backend-doc-string` |
| Writing or running tests | `backend-pytest` |
| API flow tests, refactor gate | `backend-e2e-test` |
| Planning documents, Readme or handoff changes | `backend-docs` |
| Template, CSS, JS, label changes | `backend-ui-templates` |
| Tier M or L relay | `orchestrate-subagents` |
| Branch, commit | `vcs-workflow` |

## Final report

What was built; tests added and what they cover; the backup filename; what was **not** checked; stale migration or DB issues waiting on the user; adjacent problems noticed but left alone.
