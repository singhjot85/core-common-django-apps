---
slug: <feature-slug>
tier: M
status: planning
date: <YYYY-MM-DD>
analysis: docs/<feature-slug>/analysis.md
readme: <module>/Readme.md
---
# <feature-slug>

<!-- READ FIRST. Facts and file paths only, no narrative. This file says WHAT TO DO. The reasons are in analysis.md; the approved design is the Readme draft. Delete a section that has nothing to say; never write "N/A". Only the planner edits Constraints through Not doing. Every other role edits only Definition of done (tick with evidence) and Handoff notes (max 5 bullets per role). status values: planning | implementing | finishing | done. -->

## Constraints
<!-- The user's own words, verbatim. Every role obeys these. Examples: "no push", "Python only", "do not touch templates". -->
-

## Goal
<!-- 1-3 lines: what exists after this change that does not exist now. -->

## Decisions
<!-- One line per decision in analysis.md, with the same ID. No reasons here; they stay in analysis.md. -->
- D1: <what>

## Design
<!-- The Readme sections the implementer builds to and the finisher tests against. If the design cannot be built as written, stop with needs-decision; do not diverge. -->
- `<module>/Readme.md#data-model-er`

## Reuse
<!-- Existing mechanisms this change builds on, as paths. Found with graphify, not from memory. -->
-

## Change list
<!-- One row per file. Mark files that do not exist yet with (new). The implementer touches only these. -->
| File | Purpose |
| --- | --- |
| `path/to/existing.py` | what changes |
| `path/to/created.py` (new) | why it exists |

## Definition of done
<!-- Verifiable. Each item names a file or a command. Tick as: - [x] item - evidence: <file or command result>. Keep only the items that apply. -->
- [ ] Unit tests for the behaviour in `path/to/tests/test_x.py`
- [ ] One test per row of the FSM transition table, valid and invalid, in `path/to/tests/test_x.py` (only if the Readme has an FSM)
- [ ] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean)
- [ ] Readme verified against the code: `python scripts/check_docs.py path/to/Readme.md --phase done`
- [ ] `poetry run pre-commit run --all-files` clean
- [ ] `make t TEST_DIR=path/to/tests` passes
- [ ] Backup taken before migrating: `make db-dump`

## Not doing
-

## Handoff notes
<!-- Each role appends at most 5 bullets for the next role: what is done, what to look at, what was deferred. -->
<!-- implementer -> finisher: -->

## Retro
<!-- Filled by the orchestrator at the end. About the agent setup, not the feature. Max 8 lines: rework rounds, what a gate caught that a role skipped, which skill or instruction was ignored, what to change in the setup. -->
