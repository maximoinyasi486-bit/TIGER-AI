#!/usr/bin/env python3
"""Validate the master capability register for missing IDs/statuses/acceptance gates."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "TIGER_MASTER_CAPABILITY_REGISTER.md"
ALLOWED = {"NOT_STARTED", "IN_PROGRESS", "CI_VERIFIED", "LIVE_VERIFIED", "BLOCKED", "DEFERRED"}
ID_PATTERN = re.compile(r"^[A-Z][A-Z0-9]*-[0-9]{2}$")


def main() -> int:
    if not REGISTER.is_file():
        raise SystemExit(f"Missing capability register: {REGISTER}")
    content = REGISTER.read_text(encoding="utf-8")
    errors: list[str] = []
    identifiers: list[str] = []
    rows = 0
    for line_number, line in enumerate(content.splitlines(), start=1):
        if not line.startswith("|") or line.startswith("| ID ") or line.startswith("|---"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 4:
            continue
        capability_id, name, status, acceptance = cells
        if not ID_PATTERN.fullmatch(capability_id):
            continue
        rows += 1
        identifiers.append(capability_id)
        if not name:
            errors.append(f"line {line_number}: {capability_id} has no capability name")
        if status not in ALLOWED:
            errors.append(f"line {line_number}: {capability_id} has invalid status {status!r}")
        if not acceptance or acceptance.lower() in {"tbd", "todo", "n/a"}:
            errors.append(f"line {line_number}: {capability_id} has no acceptance evidence")
    duplicates = sorted({item for item in identifiers if identifiers.count(item) > 1})
    if duplicates:
        errors.append("duplicate capability IDs: " + ", ".join(duplicates))
    for section in "ABCDEFGHI":
        if not re.search(rf"^## {section}\\.", content, re.MULTILINE):
            errors.append(f"missing register section {section}")
    if rows < 40:
        errors.append(f"register unexpectedly contains only {rows} capability rows")
    if errors:
        print("Capability register validation FAILED:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"Capability register validation passed: {rows} unique capabilities across sections A-I.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
