"""Prompt files, versioned by file name.

Versions are recorded on every agent run (agent_runs.prompt_versions). DB-managed versions
with activate and rollback arrive in Week 5 (FR-40).
"""

from functools import cache
from pathlib import Path

_DIR = Path(__file__).parent

ROUTER = ("router", 1)
KRISHA_REPLY = ("krisha_reply", 1)


@cache
def load(prompt: tuple[str, int]) -> str:
    name, version = prompt
    return (_DIR / f"{name}.v{version}.md").read_text(encoding="utf-8")
