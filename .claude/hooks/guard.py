"""PreToolUse hook for Edit/Write/MultiEdit. Protects rules from AGENTS.md:

- rule 9:  .env files hold secrets; never written by an agent       -> deny
- rule 8:  generated code (*.gen.go) is regenerated, not edited     -> deny
- rule 7:  migrations already on the base branch are never edited   -> deny
- rule 11: changing an existing eval case needs a human decision    -> ask

CI (scripts/ci/check_migrations.py, check_pr.py) enforces the same rules for everyone;
this hook just catches it earlier in a Claude Code session.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path, PurePosixPath


def decide(path: str, base_files: Callable[[], list[str]]) -> tuple[str, str] | None:
    """path is repo-relative with forward slashes. base_files lists the files on the base branch.
    Returns (decision, reason) or None to allow."""
    name = PurePosixPath(path).name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "deny", "Rule 9: .env holds secrets and is edited by hand only. Change .env.example instead."
    if name.endswith(".gen.go"):
        return "deny", (
            "Rule 8: generated code. Change contracts/business-api.openapi.yaml, then run "
            "`go generate ./internal/api` in backend/business-api."
        )
    if "/migrations/" in f"/{path}" and path in base_files():
        return "deny", "Rule 7: this migration is already applied. Add a new NNNNNN_name.up.sql instead."
    if path.startswith("evaluation/scenarios/") and path.endswith(".yaml") and path in base_files():
        return "ask", (
            "Rule 11: this changes an existing eval case. Only the author decides that. "
            "Confirm the case is wrong (not the code) before allowing."
        )
    return None


def _base_files(root: Path) -> list[str]:
    for ref in ("origin/main", "main", "HEAD"):
        out = subprocess.run(
            ["git", "-C", str(root), "ls-tree", "-r", "--name-only", ref], capture_output=True, text=True
        )
        if out.returncode == 0:
            return out.stdout.splitlines()
    return []


def _checkout(path: Path) -> tuple[Path, Path] | None:
    """(shared .git dir, checkout root) for a path, or None when it isn't in a checkout.

    Reads the .git entry instead of running git: this hook runs on every edit.
    """
    for folder in (path, *path.parents):
        git = folder / ".git"
        if git.is_dir():
            return git.resolve(), folder
        if git.is_file():  # a linked worktree: "gitdir: <main>/.git/worktrees/<name>"
            own = folder / git.read_text(encoding="utf-8").removeprefix("gitdir:").strip()
            common = own / "commondir"
            shared = own / common.read_text(encoding="utf-8").strip() if common.is_file() else own
            return shared.resolve(), folder
    return None


def repo_path(file: Path, root: Path) -> str | None:
    """Path relative to the checkout holding the file, or None if it belongs to another project.

    Work happens in worktrees (.claude/worktrees/<name>/), so the file's checkout is often not
    the one the session was opened in. Checkouts of one repo share a git common dir.
    """
    ours, theirs = _checkout(root), _checkout(file.parent)
    if ours and theirs and ours[0] == theirs[0]:
        root = theirs[1]
    try:
        return file.relative_to(root).as_posix()
    except ValueError:
        return None


def main() -> int:
    event = json.load(sys.stdin)
    file_path = (event.get("tool_input") or {}).get("file_path")
    if not file_path:
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or ".").resolve()
    rel = repo_path(Path(file_path).resolve(), root)
    if rel is None:
        return 0  # outside the repo: not ours to guard
    result = decide(rel, lambda: _base_files(root))
    if result:
        decision, reason = result
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": decision,
                        "permissionDecisionReason": reason,
                    }
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
