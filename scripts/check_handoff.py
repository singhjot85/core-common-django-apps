#!/usr/bin/env python3
"""
Lint a docs/<slug>/handoff.md for structure, placeholders, size and completion.

Usage:
    python scripts/check_handoff.py docs/<slug>/handoff.md               # after planning
    python scripts/check_handoff.py docs/<slug>/handoff.md --phase done  # before closing
"""

import argparse
import re
import sys
from pathlib import Path

PLAN_SECTIONS = [
    "Constraints",
    "Goal",
    "Decisions",
    "Design",
    "Reuse",
    "Change list",
    "Definition of done",
    "Not doing",
]
REQUIRED = {
    "M": PLAN_SECTIONS,
    "L": [*PLAN_SECTIONS, "E2E flows", "Roles", "Risks and compatibility"],
}
MAX_LINES = {"M": 90, "L": 200}
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
PLACEHOLDER = re.compile(
    r"\bTBD\b|\bTODO\b|\bFIXME\b|\?\?\?|<[a-z][^<>\n]*>", re.IGNORECASE
)
CHECKBOX = re.compile(r"^\s*- \[( |x)\] (.*)$")
EMPTY_LINES = {"", "-"}


def front_matter_value(text: str, key: str) -> str:
    """
    Return a front matter value such as tier or status, or an empty string.
    """
    match = re.search(rf"^{key}:[ \t]*([A-Za-z]+)", text, re.MULTILINE)
    return match.group(1) if match else ""


def front_matter_raw(text: str, key: str) -> str:
    """
    Return the raw front matter value for key, without a trailing '# comment'.
    """
    match = re.search(rf"^{re.escape(key)}:[ \t]*([^#\n]*)", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def split_sections(text: str) -> dict[str, list[str]]:
    """
    Map each '## Heading' to its body lines, skipping blank lines and bare dashes.
    """
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = sections.setdefault(line[3:].strip(), [])
        elif current is not None and line.strip() not in EMPTY_LINES:
            current.append(line)
    return sections


def checklist(sections: dict[str, list[str]]) -> list[tuple[bool, str]]:
    """
    Return (ticked, text) for each item under Definition of done.
    """
    found = (CHECKBOX.match(line) for line in sections.get("Definition of done", []))
    return [(m.group(1) == "x", m.group(2)) for m in found if m]


def change_list_paths(sections: dict[str, list[str]]) -> list[tuple[str, bool]]:
    """
    Return (path, is_new) for each backticked path in the Change list table.
    """
    rows = []
    for line in sections.get("Change list", []):
        match = re.search(r"`([^`]+)`\s*(\(new\))?", line)
        if match:
            rows.append((match.group(1), bool(match.group(2))))
    return rows


def check_size(tier: str, text: str) -> list[str]:
    """
    Report a handoff that is longer than its tier allows.
    """
    count = sum(1 for line in text.splitlines() if line.strip())
    cap = MAX_LINES[tier]
    return (
        [f"{count} non-empty lines; the cap for tier {tier} is {cap}"]
        if count > cap
        else []
    )


def check_checklist_items(sections: dict[str, list[str]]) -> list[str]:
    """
    Report Definition of done items that name no file and no command.
    """
    return [
        f"checklist item names no file or command: {item}"
        for _, item in checklist(sections)
        if "`" not in item and "/" not in item
    ]


def check_change_list(sections: dict[str, list[str]], root: Path) -> list[str]:
    """
    Report Change list paths that do not exist and are not marked (new).
    """
    return [
        f"change list path does not exist and is not marked (new): {path}"
        for path, is_new in change_list_paths(sections)
        if not is_new and not (root / path).exists()
    ]


def check_reference(key: str, relative: str, root: Path) -> list[str]:
    """
    Report a referenced file that is missing, or a Readme that is not on the template.
    """
    target = root / relative
    if not target.is_file():
        return [f"{key} file does not exist: {relative}"]
    on_template = re.search(r"^kind:", target.read_text(encoding="utf-8"), re.MULTILINE)
    if key == "readme" and not on_template:
        return [
            f"{relative} is not on the Readme template yet (no 'kind:' front matter)"
        ]
    return []


def check_references(text: str, root: Path) -> list[str]:
    """
    Check the analysis and readme paths named in the front matter.
    """
    problems = []
    for key in ("analysis", "readme"):
        paths = front_matter_raw(text, key).split()
        if not paths:
            problems.append(f"front matter '{key}:' is missing")
        for relative in paths:
            problems += check_reference(key, relative, root)
    return problems


def check_plan(
    tier: str, text: str, sections: dict[str, list[str]], root: Path
) -> list[str]:
    """
    Run every check that applies once planning is finished.
    """
    problems = [
        f"section '{name}' is missing or empty"
        for name in REQUIRED[tier]
        if not sections.get(name)
    ]
    problems += [
        f"unfilled placeholder: {m.group(0)}" for m in PLACEHOLDER.finditer(text)
    ]
    problems += check_size(tier, text)
    problems += check_checklist_items(sections)
    problems += check_change_list(sections, root)
    problems += check_references(text, root)
    return problems


def check_done(text: str, sections: dict[str, list[str]]) -> list[str]:
    """
    Run the checks that apply before the task is closed.
    """
    problems = []
    for ticked, item in checklist(sections):
        if not ticked:
            problems.append(f"not done: {item}")
        elif "evidence:" not in item:
            problems.append(f"ticked without evidence: {item}")
    for name in ("Handoff notes", "Retro"):
        if not sections.get(name):
            problems.append(f"section '{name}' is empty")
    if front_matter_value(text, "status") != "done":
        problems.append("front matter status is not 'done'")
    return problems


def parse_args() -> argparse.Namespace:
    """
    Parse the command line.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="path to handoff.md")
    parser.add_argument("--phase", choices=["plan", "done"], default="plan")
    parser.add_argument("--root", default=".", help="repo root for Change list paths")
    return parser.parse_args()


def main() -> int:
    """
    Run the checks, print the problems and return the exit code.
    """
    args = parse_args()
    text = COMMENT.sub("", Path(args.path).read_text(encoding="utf-8"))
    tier = front_matter_value(text, "tier").upper()
    if tier not in REQUIRED:
        sys.stdout.write("- tier must be M or L (tier S has no handoff file)\n")
        return 1
    sections = split_sections(text)
    problems = check_plan(tier, text, sections, Path(args.root))
    if args.phase == "done":
        problems += check_done(text, sections)
    for problem in problems:
        sys.stdout.write(f"- {problem}\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
