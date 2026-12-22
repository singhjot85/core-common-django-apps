#!/usr/bin/env bash
# Changed-files quality gate: code shape, docstrings, typing, and the planning documents.
# Run from the repo root on the host (like pre-commit).
#
# It compares the working tree with the merge base of BASE and HEAD, so committed and
# uncommitted changes to tracked files are both seen. New files must be committed or
# `git add`ed first; untracked files are invisible to git diff.
#
#   scripts/quality_gate.sh               # lint changed .py files, handoffs, analyses, Readmes
#   PHASE=done scripts/quality_gate.sh    # also require handoffs complete and Readmes verified
set -euo pipefail

BASE="${BASE:-origin/main}"
PHASE="${PHASE:-plan}"
RUFF="${RUFF:-poetry run ruff}"
GATE_CONFIG="${GATE_CONFIG:-ruff.gate.toml}"
HANDOFF_CHECK="${HANDOFF_CHECK:-scripts/check_handoff.py}"
DOCS_CHECK="${DOCS_CHECK:-scripts/check_docs.py}"

MERGE_BASE="$(git merge-base "$BASE" HEAD)"
changed() { git diff --name-only --diff-filter=ACMR "$MERGE_BASE" -- "$@"; }

status=0

py_files="$(changed '*.py')"
if [ -n "$py_files" ]; then
  # Word splitting is intended: one argument per file.
  # shellcheck disable=SC2086
  $RUFF check --config "$GATE_CONFIG" $py_files || status=1
fi

for handoff in $(changed 'docs/*/handoff.md'); do
  echo "handoff: $handoff"
  python3 "$HANDOFF_CHECK" "$handoff" --phase "$PHASE" || status=1
done

for analysis in $(changed 'docs/*/analysis.md'); do
  echo "analysis: $analysis"
  handoff="$(dirname "$analysis")/handoff.md"
  if [ -f "$handoff" ]; then
    python3 "$DOCS_CHECK" "$analysis" --phase "$PHASE" --handoff "$handoff" || status=1
  else
    python3 "$DOCS_CHECK" "$analysis" --phase "$PHASE" || status=1
  fi
done

for readme in $(changed '*Readme.md' '*README.md'); do
  # A Readme without 'kind:' front matter is legacy: it is not on the template yet.
  grep -q '^kind:' "$readme" || continue
  echo "readme: $readme"
  python3 "$DOCS_CHECK" "$readme" --phase "$PHASE" || status=1
done

exit "$status"
