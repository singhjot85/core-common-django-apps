---
slug: <feature-slug>
tier: L
status: planning
date: <YYYY-MM-DD>
analysis: docs/<feature-slug>/analysis.md
readme: <module>/Readme.md
---
# <feature-slug>

<!-- READ FIRST. Facts and file paths only, no narrative. This file says WHAT TO DO. The reasons are in analysis.md; the approved design is the Readme draft of each module (list every module's Readme on the readme: line, separated by spaces). Delete a section that has nothing to say; never write "N/A". Only the planner edits Constraints through Risks and compatibility. Every other role edits only Definition of done (tick with evidence) and Handoff notes (max 5 bullets per role). status values: planning | implementing | testing | documenting | reviewing | done. -->

## Constraints
<!-- The user's own words, verbatim. Every role obeys these. -->
-

## Goal
<!-- 1-3 lines: what exists after this change that does not exist now. -->

## Decisions
<!-- One line per decision in analysis.md, with the same ID. No reasons here; they stay in analysis.md. -->
- D1: <what>

## Design
<!-- The Readme sections (ER, FSM, flows, interface, settings) the implementer builds to and the tester and reviewer check against. If the design cannot be built as written, stop with needs-decision; do not diverge. -->
- `<module>/Readme.md#data-model-er`

## Reuse
<!-- Existing mechanisms this change builds on, as paths. Found with graphify, not from memory. -->
-

## Change list
<!-- One row per file, grouped by section. Mark files that do not exist yet with (new). A section is the unit one implementer session takes, so keep each to about one module. -->
| Section | File | Purpose |
| --- | --- | --- |
| A | `path/to/existing.py` | what changes |
| A | `path/to/created.py` (new) | why it exists |

## E2E flows
<!-- One line per flow in the Readme Flows section, with the same name. The tester covers each through the API, from first call to last assertion, including the tenant-isolation step. -->
-

## Roles
<!-- Model hints are advice for the harness: strong | mid | cheap. -->
| Role | Owns | Model hint |
| --- | --- | --- |
| implementer | Change list sections, in order | strong |
| tester | unit tests, FSM transition tests and the E2E flows | mid |
| docs | docstring and type audit of the diff, Readme verification | cheap |
| reviewer | read-only review against this file and the Readme design | strong |

## Risks and compatibility
<!-- Public interfaces that must not change (signatures, swappable keys, serializer fields, task signatures), migrations, data volume, host adoption notes. -->
-

## Definition of done
<!-- Verifiable. Each item names a file or a command. Tick as: - [x] item - evidence: <file or command result>. -->
- [ ] Unit tests in `path/to/tests/`
- [ ] One test per row of each FSM transition table, valid and invalid (only for modules whose Readme has an FSM)
- [ ] E2E flows in `path/to/tests/e2e/test_x.py`, one per Readme flow
- [ ] Tenant isolation test for the new tenant-scoped data
- [ ] Every new or changed function has a docstring and full type annotations (`scripts/quality_gate.sh` clean)
- [ ] Every Readme verified against the code: `python scripts/check_docs.py path/to/Readme.md --phase done`
- [ ] `poetry run pre-commit run --all-files` clean
- [ ] `make t` passes
- [ ] Diff coverage on changed lines meets the bar
- [ ] Backup taken before migrating: `make db-dump`

## Not doing
-

## Handoff notes
<!-- Each role appends at most 5 bullets for the next role. -->
<!-- implementer -> tester: -->
<!-- tester -> docs: -->
<!-- docs -> reviewer: -->
<!-- reviewer -> orchestrator: -->

## Retro
<!-- Filled by the orchestrator at the end. About the agent setup, not the feature. Max 8 lines: rework rounds, what a gate caught that a role had skipped, which skill or instruction was ignored, what to change in the setup. -->
