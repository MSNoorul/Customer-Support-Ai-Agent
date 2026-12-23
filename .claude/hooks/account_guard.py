"""PreToolUse hook for Bash/PowerShell: GitHub commands must run as the expected account.

Opt-in per machine. Set EXPECTED_GH_USER (and usually GH_CONFIG_DIR) in your own
.claude/settings.local.json, which is gitignored:

    {"env": {"EXPECTED_GH_USER": "<your login>", "GH_CONFIG_DIR": "<a gh config dir for that login>"}}

Then any `gh ...` or `git push` is denied unless `gh api user` is that login. So are
commands that switch gh identity or push to another account's URL. Without the variable
this hook does nothing.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys

SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]")
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _segments(command: str) -> list[list[str]]:
    """Each simple command as tokens, with leading VAR=value assignments kept as tokens."""
    out = []
    for seg in SEGMENT_SPLIT.split(command):
        try:
            tokens = shlex.split(seg, posix=True)
        except ValueError:
            tokens = seg.split()
        if tokens:
            out.append(tokens)
    return out


def _program(tokens: list[str]) -> tuple[str, list[str]]:
    i = 0
    while i < len(tokens) and ENV_ASSIGN.match(tokens[i]):
        i += 1
    if i < len(tokens) and tokens[i] == "cd":
        return "cd", tokens[i + 1 :]
    return (tokens[i], tokens[i + 1 :]) if i < len(tokens) else ("", [])


def touches_github(command: str) -> bool:
    for tokens in _segments(command):
        prog, args = _program(tokens)
        if prog == "gh" or (prog == "git" and "push" in args):
            return True
    return False


def decide(command: str, current_user: str, expected: str) -> str | None:
    """Return a deny reason, or None to allow."""
    if not expected:
        return None
    for tokens in _segments(command):
        prog, args = _program(tokens)
        if prog not in ("gh", "git"):
            continue
        if any(t.startswith("GH_CONFIG_DIR=") for t in tokens):
            return "Changing GH_CONFIG_DIR inside a command could switch GitHub accounts. Use the project setting."
        if prog == "gh" and args[:2] == ["auth", "switch"]:
            return "Switching gh accounts is blocked in this project."
        if "surepath" in " ".join(tokens).lower():
            return "This project never uses the work GitHub account or its URLs."
        if prog == "git" and "push" in args:
            urls = [a for a in args if "github" in a.lower()]
            if any(expected.lower() not in u.lower() for u in urls):
                return f"Pushing to a GitHub URL outside {expected}'s account is blocked."
    if touches_github(command) and current_user != expected:
        who = current_user or "an unknown account"
        return (
            f"GitHub commands here must run as {expected}, but gh is logged in as {who}. "
            "Check GH_CONFIG_DIR in .claude/settings.local.json."
        )
    return None


def _current_user() -> str:
    try:
        out = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True, timeout=15)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def main() -> int:
    event = json.load(sys.stdin)
    command = (event.get("tool_input") or {}).get("command", "")
    expected = os.environ.get("EXPECTED_GH_USER", "")
    if not expected or not command:
        return 0
    relevant = touches_github(command) or re.search(r"\b(gh|git)\b", command)
    if not relevant:
        return 0
    reason = decide(command, _current_user() if touches_github(command) else expected, expected)
    if reason:
        out = {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}
        print(json.dumps({"hookSpecificOutput": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
