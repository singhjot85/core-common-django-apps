#!/usr/bin/env python3
"""
Lint docs/<slug>/analysis.md and templated Readme.md files for structure and completion.

Usage:
    python scripts/check_docs.py docs/<slug>/analysis.md [--handoff docs/<slug>/handoff.md]
    python scripts/check_docs.py <module>/Readme.md [--phase done] [--render]
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
PLACEHOLDER = re.compile(
    r"\bTBD\b|\bTODO\b|\bFIXME\b|\?\?\?|<[a-z][^<>\n]*>", re.IGNORECASE
)
MERMAID_BLOCK = re.compile(r"```mermaid\n(.*?)```", re.DOTALL)
DECISION_ID = re.compile(r"^\s*-\s*(D\d+)\s*:", re.MULTILINE)
EMPTY_LINES = {"", "-"}


def front_matter_value(text: str, key: str) -> str:
    """
    Return the stripped front matter value for key, or an empty string.
    """
    match = re.search(rf"^{re.escape(key)}:[ \t]*([^\n]*)", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def split_sections(text: str) -> dict[str, list[str]]:
    """
    Map each '## Heading' to its non-empty body lines.
    """
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = sections.setdefault(line[3:].strip(), [])
        elif current is not None and line.strip() not in EMPTY_LINES:
            current.append(line)
    return sections


INLINE_CODE = re.compile(r"`[^`\n]+`")


def check_placeholders(text: str) -> list[str]:
    """
    Report any unfilled placeholder tokens remaining in the document.
    """
    cleaned = INLINE_CODE.sub("", text)
    return [
        f"unfilled placeholder: {m.group(0)}" for m in PLACEHOLDER.finditer(cleaned)
    ]


def check_mermaid(text: str) -> list[str]:
    """
    Validate Mermaid diagrams with mmdc when installed and --render is passed.
    """
    mmdc = shutil.which("mmdc")
    if not mmdc:
        return []
    problems: list[str] = []
    for idx, match in enumerate(MERMAID_BLOCK.finditer(text), start=1):
        with tempfile.NamedTemporaryFile("w", suffix=".mmd", encoding="utf-8") as tmp:
            tmp.write(match.group(1))
            tmp.flush()
            result = subprocess.run(
                [mmdc, "-i", tmp.name, "-o", f"{tmp.name}.svg"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                err = (result.stderr or result.stdout).strip().splitlines()[-1:]
                problems.append(
                    f"mermaid block #{idx} failed to render: {err[0] if err else 'error'}"
                )
    return problems


def _check_handoff_decisions(text: str, handoff_path: str) -> list[str]:
    """
    Verify every decision ID cited in handoff.md exists in analysis.md.
    """
    handoff_text = COMMENT.sub("", Path(handoff_path).read_text(encoding="utf-8"))
    analysis_ids = set(DECISION_ID.findall(text))
    return [
        f"handoff decision '{did}' is missing from analysis.md"
        for did in sorted(set(DECISION_ID.findall(handoff_text)))
        if did not in analysis_ids
    ]


def check_analysis(
    text: str,
    sections: dict[str, list[str]],
    phase: str,
    handoff_path: str | None,
) -> list[str]:
    """
    Validate analysis.md front matter, required sections, and decision IDs.
    """
    problems = [
        f"front matter '{key}:' is missing"
        for key in ("slug", "tier", "status")
        if not front_matter_value(text, key)
    ]
    problems += [
        f"section '{heading}' is missing or empty"
        for heading in ("Goal", "Decisions")
        if not sections.get(heading)
    ]
    if phase == "done" and front_matter_value(text, "status") not in {
        "approved",
        "done",
    }:
        problems.append("front matter status must be 'approved' or 'done'")
    if handoff_path:
        problems += _check_handoff_decisions(text, handoff_path)
    return problems + check_placeholders(text)


def check_readme(
    text: str,
    sections: dict[str, list[str]],
    phase: str,
    render: bool,
) -> list[str]:
    """
    Validate templated Readme.md front matter, purpose section, and diagrams.
    """
    problems: list[str] = []
    for key in ("kind", "status"):
        if not front_matter_value(text, key):
            problems.append(f"front matter '{key}:' is missing")
    if not sections.get("Purpose"):
        problems.append("section 'Purpose' is missing or empty")
    if phase == "done":
        if front_matter_value(text, "status") != "verified":
            problems.append("front matter status must be 'verified' at --phase done")
        if not front_matter_value(text, "verified-against"):
            problems.append(
                "front matter 'verified-against:' is missing at --phase done"
            )
    if render:
        problems += check_mermaid(text)
    return problems + check_placeholders(text)


def parse_args() -> argparse.Namespace:
    """
    Parse command-line arguments.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="path to analysis.md or Readme.md")
    parser.add_argument("--phase", choices=["plan", "done"], default="plan")
    parser.add_argument("--handoff", help="optional handoff.md to cross-check IDs")
    parser.add_argument(
        "--render", action="store_true", help="render mermaid blocks with mmdc"
    )
    return parser.parse_args()


def main() -> int:
    """
    Run doc checks, print findings, and return exit code.
    """
    args = parse_args()
    target = Path(args.path)
    text = COMMENT.sub("", target.read_text(encoding="utf-8"))
    sections = split_sections(text)
    if target.name.lower() == "readme.md":
        problems = check_readme(text, sections, args.phase, args.render)
    else:
        problems = check_analysis(text, sections, args.phase, args.handoff)
    for problem in problems:
        sys.stdout.write(f"- {problem}\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
