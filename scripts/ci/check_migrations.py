"""Migration gate (AGENTS.md rule 7): migrations are forward-only and applied ones never change.

Fails when a migration that exists on the base branch is modified, deleted or renamed, when a
new file doesn't match NNNNNN_name.up.sql, or when its number isn't after the service's last one.

CI:         python scripts/ci/check_migrations.py --base origin/main
pre-commit: python scripts/ci/check_migrations.py --staged   (applied = on origin/main or main)
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import PurePosixPath

NAME_RE = re.compile(r"^(\d{6})_[a-z0-9_]+\.up\.sql$")


def _is_migration(path: str) -> bool:
    return "/migrations/" in f"/{path}" and path.endswith(".sql")


def check(changes: list[tuple[str, ...]], base_files: list[str]) -> list[str]:
    """changes: (git status, path) or, for renames/copies, (status, old path, new path).
    base_files: migration paths on the base branch (the applied ones)."""
    errors: list[str] = []
    applied = set(base_files)
    last: dict[str, int] = {}
    for path in base_files:
        p = PurePosixPath(path)
        if m := NAME_RE.match(p.name):
            last[str(p.parent)] = max(last.get(str(p.parent), 0), int(m.group(1)))

    added: list[str] = []
    for status, path, *rest in changes:
        kind = status[0]
        if _is_migration(path) and path in applied and kind in "MDR":
            errors.append(f"{path}: applied migrations are never edited, renamed or deleted. Add a new one instead.")
        if kind in "RC" and rest:
            added.append(rest[0])  # the new path of a rename/copy is a new file
        elif kind == "A":
            added.append(path)

    seen: dict[tuple[str, int], str] = {}
    for path in (a for a in added if _is_migration(a)):
        p = PurePosixPath(path)
        m = NAME_RE.match(p.name)
        if not m:
            errors.append(f"{path}: name must be NNNNNN_snake_case.up.sql (forward-only, no down files).")
            continue
        number, folder = int(m.group(1)), str(p.parent)
        if number <= last.get(folder, 0):
            errors.append(f"{path}: number must come after {last.get(folder, 0):06d}, the last migration on the base.")
        if (folder, number) in seen:
            errors.append(f"{path}: duplicate number {number:06d}, also used by {seen[(folder, number)]}.")
        seen[(folder, number)] = path
    return errors


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def _ref_exists(ref: str) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "-q", ref], capture_output=True).returncode == 0


def main() -> int:
    ap = argparse.ArgumentParser()
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--base", help="base ref to compare with, e.g. origin/main")
    group.add_argument("--staged", action="store_true", help="check staged changes against HEAD")
    args = ap.parse_args()

    if args.staged:
        # Only migrations already on main are applied; ones added earlier on this branch may still change.
        diff = _git("diff", "--name-status", "--cached", "HEAD")
        base = next((r for r in ("origin/main", "main") if _ref_exists(r)), "HEAD")
    else:
        base = args.base
        diff = _git("diff", "--name-status", f"{base}...HEAD")
    changes = [tuple(line.split("\t")) for line in diff.splitlines() if line.strip()]
    base_files = [p for p in _git("ls-tree", "-r", "--name-only", base).splitlines() if _is_migration(p)]

    errors = check(changes, base_files)
    for e in errors:
        print(f"::error::{e}")
    if not errors:
        print("Migrations OK: forward-only, applied files unchanged.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
