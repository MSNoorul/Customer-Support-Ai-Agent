"""Is this change large? Large changes get /simplify and the architecture review before a PR.

Large means any of: over MAX_LINES changed lines, over MAX_FILES files, more than one service,
or a sensitive path (auth, money, prompts and agent behaviour, migrations) at any size.
Generated code and lock files don't count.

Usage:  python scripts/ci/pr_size.py [--base origin/main]

Counts commits since the base plus uncommitted and new files. Prints "large" or "small"
with the reasons. Exit code is 0 for both, and non-zero only when git fails.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

from check_pr import AGENT_PATHS

MAX_LINES = 400
MAX_FILES = 10
SERVICES = {
    "backend/business-api/": "business-api",
    "ai-orchestrator/": "ai-orchestrator",
    "frontend/customer-chat/": "customer-chat",
    "frontend/operations-dashboard/": "operations-dashboard",
}
# Eval cases need evals (check_pr.py) but not an architecture review, so only the agent's code counts here.
AGENT_CODE = (*(p for p in AGENT_PATHS if p.startswith("ai-orchestrator/")), "ai-orchestrator/app/rag/")
SENSITIVE_RE = re.compile(
    r"/auth/|/migrations/|^backend/business-api/internal/.*(?:refund|payment|cancel|compensation)"
)
GENERATED_RE = re.compile(r"\.gen\.go$|(?:^|/)(?:go\.sum|package-lock\.json|pnpm-lock\.yaml|uv\.lock)$")


def classify(files: list[tuple[str, int]]) -> list[str]:
    """files is (path, changed lines). Returns why the change is large; empty means small."""
    counted = [(path, lines) for path, lines in files if not GENERATED_RE.search(path)]
    reasons = []
    total = sum(lines for _, lines in counted)
    if total > MAX_LINES:
        reasons.append(f"{total} changed lines (limit {MAX_LINES})")
    if len(counted) > MAX_FILES:
        reasons.append(f"{len(counted)} files (limit {MAX_FILES})")
    services = sorted({name for path, _ in counted for prefix, name in SERVICES.items() if path.startswith(prefix)})
    if len(services) > 1:
        reasons.append(f"touches {len(services)} services: {', '.join(services)}")
    reasons += [
        f"sensitive path: {path}" for path, _ in counted if path.startswith(AGENT_CODE) or SENSITIVE_RE.search(path)
    ]
    return reasons


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


def changed_files(base: str, root: Path) -> list[tuple[str, int]]:
    fork = _git(root, "merge-base", base, "HEAD").strip()
    files = []
    for row in _git(root, "diff", "--numstat", "--no-renames", "-z", fork).split("\0"):
        if row:
            added, deleted, path = row.split("\t", 2)
            files.append((path, 0 if added == "-" else int(added) + int(deleted)))  # "-" is a binary file
    for path in _git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0"):
        if path:
            files.append((path, len((root / path).read_bytes().splitlines())))
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Is this change large?")
    parser.add_argument("--base", default="origin/main")
    args = parser.parse_args()
    root = Path(_git(Path("."), "rev-parse", "--show-toplevel").strip())
    reasons = classify(changed_files(args.base, root))
    print("large" if reasons else "small")
    for reason in reasons:
        print(f"- {reason}")


if __name__ == "__main__":
    main()
