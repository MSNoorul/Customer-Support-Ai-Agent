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
from pathlib import Path, PurePosixPath


def decide(path: str, base_files: list[str]) -> tuple[str, str] | None:
    """path is repo-relative with forward slashes. Returns (decision, reason) or None to allow."""
    name = PurePosixPath(path).name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "deny", "Rule 9: .env holds secrets and is edited by hand only. Change .env.example instead."
    if name.endswith(".gen.go"):
        return "deny", (
            "Rule 8: generated code. Change contracts/business-api.openapi.yaml, then run "
            "`go generate ./internal/api` in backend/business-api."
        )
    if "/migrations/" in f"/{path}" and path in base_files:
        return "deny", "Rule 7: this migration is already applied. Add a new NNNNNN_name.up.sql instead."
    if path.startswith("evaluation/scenarios/") and path.endswith(".yaml") and path in base_files:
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


def main() -> int:
    event = json.load(sys.stdin)
    file_path = (event.get("tool_input") or {}).get("file_path")
    if not file_path:
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or ".").resolve()
    try:
        rel = Path(file_path).resolve().relative_to(root).as_posix()
    except ValueError:
        return 0  # outside the repo: not ours to guard
    result = decide(rel, _base_files(root))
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
